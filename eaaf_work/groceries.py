"""Quick shared shopping lists; explicit purchase state, no ordering or price lookup."""
import time,unicodedata
from uuid import uuid4,UUID
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator
from psycopg.types.json import Jsonb
from .shared_workspaces import SharedWorkspaces
from .conversations import ConversationError

class GroceryInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    name:str=Field(min_length=1,max_length=150)
    request_id:UUID
    @field_validator('name')
    @classmethod
    def name_text(cls,value):
        value=' '.join(value.split())
        if not value or any(unicodedata.category(x).startswith('C') for x in value):raise ValueError('Enter a product name')
        return value
class GroceryState(BaseModel):
    model_config=ConfigDict(extra='forbid')
    bought:StrictBool
    revision:StrictInt=Field(ge=0)
def serialize(row):return dict(id=str(row['id']),name=row['name'],bought=row['bought'],revision=row['revision'])
class Groceries(SharedWorkspaces):
    def initialize(self):
        super().initialize()
        with self.sessions.connect() as db:
            db.execute('SELECT pg_advisory_xact_lock(1161904454,12)')
            db.execute("""
                CREATE TABLE IF NOT EXISTS work_grocery_items(id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_grocery_workspaces(id) ON DELETE CASCADE,name TEXT NOT NULL,normalized TEXT NOT NULL,bought BOOLEAN NOT NULL DEFAULT false,active BOOLEAN NOT NULL DEFAULT true,revision BIGINT NOT NULL DEFAULT 0,created_at BIGINT NOT NULL,updated_at BIGINT NOT NULL);
                CREATE UNIQUE INDEX IF NOT EXISTS work_grocery_items_name ON work_grocery_items(workspace_id,normalized) WHERE active;
                CREATE TABLE IF NOT EXISTS work_grocery_requests(workspace_id UUID NOT NULL REFERENCES work_grocery_workspaces(id) ON DELETE CASCADE,request_id UUID NOT NULL,item_id UUID NOT NULL REFERENCES work_grocery_items(id) ON DELETE CASCADE,normalized TEXT NOT NULL,PRIMARY KEY(workspace_id,request_id));
                CREATE TABLE IF NOT EXISTS work_grocery_audit(id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_grocery_workspaces(id) ON DELETE CASCADE,actor_id UUID REFERENCES work_users(id) ON DELETE SET NULL,action TEXT NOT NULL,item_id UUID NOT NULL,before_data JSONB,created_at BIGINT NOT NULL);
            """)
    def audit(self,db,user,workspace,action,row):
        db.execute('INSERT INTO work_grocery_audit VALUES (%s,%s,%s,%s,%s,%s,%s)',(str(uuid4()),workspace,self.actor(user).user_id,action,row['id'],Jsonb(serialize(row)),int(time.time())))
    def record(self,db,workspace,identifier):
        row=db.execute('SELECT * FROM work_grocery_items WHERE id=%s AND workspace_id=%s AND active',(identifier,workspace)).fetchone()
        if not row:raise ConversationError(404,'Product not found')
        return row
    def listing(self,user):
        with self.sessions.connect() as db:
            workspace=self.scope(db,user)
            rows=db.execute('SELECT * FROM work_grocery_items WHERE workspace_id=%s AND active ORDER BY bought,updated_at DESC,id',(workspace,)).fetchall()
            return dict(items=[serialize(row) for row in rows])
    def add(self,user,value):
        with self.sessions.connect() as db:return self.add_in(db,user,value)
    def add_in(self,db,user,value):
        """Use the caller's transaction for atomic cross-application creation."""
        normalized=unicodedata.normalize('NFKC',value.name).casefold()
        workspace=self.lock(db,user)
        replay=db.execute('SELECT item_id,normalized FROM work_grocery_requests WHERE workspace_id=%s AND request_id=%s',(workspace,value.request_id)).fetchone()
        if replay:
            if replay['normalized']!=normalized:raise ConversationError(409,'This request was already saved with a different product')
            return serialize(self.record(db,workspace,replay['item_id']))
        row=db.execute('SELECT * FROM work_grocery_items WHERE workspace_id=%s AND normalized=%s AND active',(workspace,normalized)).fetchone()
        if row and row['bought']:
            self.audit(db,user,workspace,'buy_again',row)
            db.execute('UPDATE work_grocery_items SET bought=false,revision=revision+1,updated_at=%s WHERE id=%s',(time.time_ns(),row['id']))
            row=self.record(db,workspace,row['id'])
        elif not row:
            count=db.execute('SELECT count(*) AS n FROM work_grocery_items WHERE workspace_id=%s AND active',(workspace,)).fetchone()['n']
            if count>=1000:raise ConversationError(409,'This list has reached 1,000 products. Remove old bought products first')
            identifier=str(uuid4());now=time.time_ns()
            db.execute('INSERT INTO work_grocery_items(id,workspace_id,name,normalized,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s)',(identifier,workspace,value.name,normalized,now,now))
            row=self.record(db,workspace,identifier);self.audit(db,user,workspace,'add',row)
        db.execute('INSERT INTO work_grocery_requests VALUES (%s,%s,%s,%s)',(workspace,value.request_id,row['id'],normalized))
        return serialize(row)
    def change(self,user,identifier,value):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);row=self.record(db,workspace,identifier)
            if row['revision']!=value.revision:raise ConversationError(409,'This product changed. Refresh the list before trying again')
            self.audit(db,user,workspace,'bought' if value.bought else 'to_buy',row)
            db.execute('UPDATE work_grocery_items SET bought=%s,revision=revision+1,updated_at=%s WHERE id=%s',(value.bought,time.time_ns(),identifier))
            return serialize(self.record(db,workspace,identifier))
    def remove(self,user,identifier,revision):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);row=self.record(db,workspace,identifier)
            if row['revision']!=revision:raise ConversationError(409,'This product changed. Refresh before removing it')
            self.audit(db,user,workspace,'remove',row)
            db.execute('UPDATE work_grocery_items SET active=false,revision=revision+1 WHERE id=%s',(identifier,))
