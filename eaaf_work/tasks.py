"""Application-independent personal/shared tasks with optional due dates."""
import time,unicodedata,re
from datetime import date
from typing import Literal
from uuid import uuid4,uuid5,NAMESPACE_URL,UUID
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator,model_validator
from psycopg.types.json import Jsonb
from .shared_workspaces import SharedWorkspaces,WorkspaceActor
from .groceries import Groceries,GroceryInput
from .conversations import ConversationError
from .rentals import today

class TaskDetails(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    title:str=Field(min_length=1,max_length=250)
    due_on:date|None=None
    application:Literal['employees','rentals','groceries','expenses']|None=None
    @field_validator('title')
    @classmethod
    def title_text(cls,value):
        value=' '.join(value.split())
        if not value or any(unicodedata.category(x).startswith('C') for x in value):raise ValueError('Enter a task title')
        return value
    @field_validator('due_on')
    @classmethod
    def supported_date(cls,value):
        if value and not date(2000,1,1)<=value<=date(2099,12,31):raise ValueError('Choose a due date between 2000 and 2099')
        return value
class ShoppingTarget(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    workspace_id:UUID
    name:str=Field(min_length=1,max_length=150)
class TaskShoppingDetails(TaskDetails):
    shopping:ShoppingTarget|None=None
    @model_validator(mode='after')
    def shopping_application(self):
        if self.shopping and self.application!='groceries':raise ValueError('Shopping details require My Groceries')
        return self
class TaskInput(TaskShoppingDetails):
    request_id:UUID
class TaskEdit(TaskShoppingDetails):
    revision:StrictInt=Field(ge=0)
class TaskState(BaseModel):
    model_config=ConfigDict(extra='forbid')
    done:StrictBool
    revision:StrictInt=Field(ge=0)
def serialize(row):return dict(id=str(row['id']),**row['data'],done=row['done'],revision=row['revision'])
class Tasks(SharedWorkspaces):
    def __init__(self,sessions):super().__init__(sessions,'task')
    def initialize(self):
        super().initialize()
        with self.sessions.connect() as db:
            db.execute('SELECT pg_advisory_xact_lock(1161904454,13)')
            db.execute("""
                CREATE TABLE IF NOT EXISTS work_tasks(id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_task_workspaces(id) ON DELETE CASCADE,data JSONB NOT NULL,request_id UUID NOT NULL,request_data JSONB NOT NULL,done BOOLEAN NOT NULL DEFAULT false,active BOOLEAN NOT NULL DEFAULT true,revision BIGINT NOT NULL DEFAULT 0,created_at BIGINT NOT NULL,updated_at BIGINT NOT NULL,UNIQUE(workspace_id,request_id));
                CREATE INDEX IF NOT EXISTS work_tasks_workspace ON work_tasks(workspace_id);
                CREATE TABLE IF NOT EXISTS work_task_audit(id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_task_workspaces(id) ON DELETE CASCADE,actor_id UUID REFERENCES work_users(id) ON DELETE SET NULL,action TEXT NOT NULL,task_id UUID NOT NULL,before_data JSONB,created_at BIGINT NOT NULL);
            """)
    def record(self,db,workspace,identifier):
        row=db.execute('SELECT * FROM work_tasks WHERE id=%s AND workspace_id=%s AND active',(identifier,workspace)).fetchone()
        if not row:raise ConversationError(404,'Task not found')
        return row
    def audit(self,db,user,workspace,action,row):
        db.execute('INSERT INTO work_task_audit VALUES (%s,%s,%s,%s,%s,%s,%s)',(str(uuid4()),workspace,self.actor(user).user_id,action,row['id'],Jsonb(serialize(row)),int(time.time())))
    def listing(self,user):
        with self.sessions.connect() as db:
            workspace=self.scope(db,user)
            rows=db.execute("SELECT * FROM work_tasks WHERE workspace_id=%s AND active ORDER BY done,data->>'due_on' NULLS LAST,updated_at DESC,id",(workspace,)).fetchall()
            return dict(tasks=[serialize(row) for row in rows],today=today().isoformat())
    def shopping(self,db,user,identifier,value,previous=None):
        if value.application!='groceries':return None
        old=(previous or {}).get('shopping')
        if value.shopping:
            target=str(value.shopping.workspace_id);name=value.shopping.name
        elif old:
            target=old['workspace_id'];name=old['name']
        else:
            target=self.actor(user).user_id
            name=re.sub(r'^(?:acheter|buy|purchase)\s+','',value.title,flags=re.I)
            if name!=value.title:name=re.sub(r"^(?:(?:du|des|de la|some|the)\s+|de l[’']\s*)",'',name,flags=re.I)
        if not name.strip() or len(name)>150:raise ConversationError(422,'Enter a product name up to 150 characters')
        request=uuid5(NAMESPACE_URL,'eaaf-task-shopping:'+str(identifier)+':'+target+':'+unicodedata.normalize('NFKC',' '.join(name.split())).casefold())
        grocery=Groceries(self.sessions)
        try:product=GroceryInput(name=name,request_id=request)
        except ValueError:raise ConversationError(422,'Enter a valid product name') from None
        saved=grocery.add_in(db,WorkspaceActor(self.actor(user).user_id,target),product)
        return dict(workspace_id=target,item_id=saved['id'],name=saved['name'])
    def add(self,user,value):
        request=value.model_dump(mode='json',exclude={'request_id'})
        data=value.model_dump(mode='json',exclude={'request_id','shopping'})
        with self.sessions.connect() as db:
            workspace=self.lock(db,user)
            replay=db.execute('SELECT * FROM work_tasks WHERE workspace_id=%s AND request_id=%s',(workspace,value.request_id)).fetchone()
            if replay:
                before=dict(replay['request_data']);before.setdefault('shopping',None)
                if not replay['active'] or before!=request:raise ConversationError(409,'This request was already saved. Refresh before adding another task')
                return serialize(replay)
            count=db.execute('SELECT count(*) AS n FROM work_tasks WHERE workspace_id=%s AND active',(workspace,)).fetchone()['n']
            if count>=5000:raise ConversationError(409,'This space has reached 5,000 tasks. Remove old completed tasks first')
            identifier=str(uuid4());now=time.time_ns()
            shopping=self.shopping(db,user,identifier,value)
            if shopping:data['shopping']=shopping
            db.execute('INSERT INTO work_tasks(id,workspace_id,data,request_id,request_data,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s)',(identifier,workspace,Jsonb(data),value.request_id,Jsonb(request),now,now))
            row=self.record(db,workspace,identifier);self.audit(db,user,workspace,'add',row);return serialize(row)
    def edit(self,user,identifier,value):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);row=self.record(db,workspace,identifier)
            if row['revision']!=value.revision:raise ConversationError(409,'Task changed. Refresh before saving')
            data=value.model_dump(mode='json',exclude={'revision','shopping'})
            shopping=self.shopping(db,user,identifier,value,row['data'])
            if shopping:data['shopping']=shopping
            self.audit(db,user,workspace,'edit',row)
            db.execute('UPDATE work_tasks SET data=%s,revision=revision+1,updated_at=%s WHERE id=%s',(Jsonb(data),time.time_ns(),identifier))
            return serialize(self.record(db,workspace,identifier))
    def change(self,user,identifier,value):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);row=self.record(db,workspace,identifier)
            if row['revision']!=value.revision:raise ConversationError(409,'Task changed. Refresh before trying again')
            self.audit(db,user,workspace,'done' if value.done else 'reopen',row)
            db.execute('UPDATE work_tasks SET done=%s,revision=revision+1,updated_at=%s WHERE id=%s',(value.done,time.time_ns(),identifier))
            return serialize(self.record(db,workspace,identifier))
    def remove(self,user,identifier,revision):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);row=self.record(db,workspace,identifier)
            if row['revision']!=revision:raise ConversationError(409,'Task changed. Refresh before removing it')
            self.audit(db,user,workspace,'remove',row)
            db.execute('UPDATE work_tasks SET active=false,revision=revision+1 WHERE id=%s',(identifier,))
