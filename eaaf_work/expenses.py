"""Private expense workspaces, integer-cent totals and authenticated supporting documents."""
import base64,csv,hashlib,time
from dataclasses import dataclass
from datetime import date
from io import BytesIO,StringIO
from uuid import uuid4,UUID
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictBool,model_validator
from psycopg.types.json import Jsonb
from .conversations import ConversationError
from .rentals import today

CATEGORIES=['Groceries','Housing','Utilities','Transport','Health','Family','Leisure','Work','Other']
MAX_FILE=2*1024*1024
@dataclass(frozen=True)
class ExpenseActor:
    user_id:str
    workspace_id:str|None=None
class AttachmentInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    name:str=Field(min_length=1,max_length=150)
    content_base64:str=Field(min_length=1,max_length=2800000)
class ExpenseInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    day:date
    amount_cents:StrictInt=Field(ge=1,le=100000000)
    category:str=Field(min_length=1,max_length=60)
    merchant:str=Field(min_length=1,max_length=150)
    paid_by:str=Field(min_length=1,max_length=100)
    note:str=Field(default='',max_length=1000)
    revision:StrictInt=Field(default=0,ge=0)
    request_id:UUID
    attachment:AttachmentInput|None=None
    remove_attachment:StrictBool=False
    @model_validator(mode='after')
    def valid(self):
        if not date(2000,1,1)<=self.day<=today():raise ValueError('Enter an actual expense date, from 2000 to today')
        if self.attachment and self.remove_attachment:raise ValueError('Choose a replacement file or removal')
        return self

def supporting_document(value):
    try:content=base64.b64decode(value.content_base64,validate=True)
    except (ValueError,TypeError):raise ConversationError(422,'Could not read the file') from None
    if not content or len(content)>MAX_FILE:raise ConversationError(422,'Choose a PDF, PNG or JPEG up to 2 MB')
    try:
        if content.startswith(b'%PDF-'):
            from pypdf import PdfReader
            reader=PdfReader(BytesIO(content))
            if reader.is_encrypted or not 1<=len(reader.pages)<=30:raise ValueError()
            extension='pdf';mime='application/pdf'
        else:
            from PIL import Image,ImageOps
            image=Image.open(BytesIO(content))
            if image.format not in ('PNG','JPEG') or image.width*image.height>5000000:raise ValueError()
            image=ImageOps.exif_transpose(image).convert('RGB');output=BytesIO();image.save(output,format='JPEG',quality=90)
            content=output.getvalue();extension='jpg';mime='image/jpeg'
            if len(content)>MAX_FILE:raise ValueError()
    except Exception:raise ConversationError(422,'Use a readable PDF (up to 30 pages), PNG or JPEG (up to 5 million pixels); 2 MB maximum') from None
    # Never use the supplied filename in a response header or filesystem path.
    return dict(content=content,mime=mime,extension=extension,original_name=value.name,sha256=hashlib.sha256(content).hexdigest())

def serialize(row):
    return dict(id=str(row['id']),**row['data'],revision=row['revision'],attachment=dict(name=row['file_name'],size=row['file_size']) if row.get('file_name') else None)

class Expenses:
    def __init__(self,sessions):self.sessions=sessions
    def initialize(self):
        with self.sessions.connect() as db:
            db.execute('SELECT pg_advisory_xact_lock(1161904454,10)')
            db.execute("""
                CREATE TABLE IF NOT EXISTS work_expense_workspaces(id UUID PRIMARY KEY REFERENCES work_users(id) ON DELETE CASCADE,name TEXT NOT NULL,created_at BIGINT NOT NULL);
                CREATE TABLE IF NOT EXISTS work_expense_members(workspace_id UUID NOT NULL REFERENCES work_expense_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,user_id UUID NOT NULL REFERENCES work_users(id) ON DELETE CASCADE,joined_at BIGINT NOT NULL,PRIMARY KEY(workspace_id,user_id));
                CREATE INDEX IF NOT EXISTS work_expense_members_user ON work_expense_members(user_id);
                CREATE TABLE IF NOT EXISTS work_expense_invites(id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_expense_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,email TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('pending','accepted','revoked')),created_at BIGINT NOT NULL,expires_at BIGINT NOT NULL,UNIQUE(workspace_id,email));
                CREATE TABLE IF NOT EXISTS work_expenses(id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_expense_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,request_id UUID NOT NULL,data JSONB NOT NULL,revision BIGINT NOT NULL DEFAULT 0,active BOOLEAN NOT NULL DEFAULT true,created_by UUID REFERENCES work_users(id) ON DELETE SET NULL,updated_by UUID REFERENCES work_users(id) ON DELETE SET NULL,UNIQUE(workspace_id,request_id));
                CREATE INDEX IF NOT EXISTS work_expenses_workspace ON work_expenses(workspace_id);
                CREATE TABLE IF NOT EXISTS work_expense_files(expense_id UUID PRIMARY KEY REFERENCES work_expenses(id) ON DELETE CASCADE,content BYTEA NOT NULL,mime TEXT NOT NULL,extension TEXT NOT NULL,original_name TEXT NOT NULL,sha256 TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS work_expense_audit(id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_expense_workspaces(id) ON DELETE CASCADE,actor_id UUID REFERENCES work_users(id) ON DELETE SET NULL,action TEXT NOT NULL,expense_id UUID NOT NULL,before_data JSONB,created_at BIGINT NOT NULL);
            """)
    @staticmethod
    def actor(user):
        return user if isinstance(user, ExpenseActor) else ExpenseActor(str(user))

    def scope(self, db, user, manage=False, write=False):
        actor = self.actor(user)
        # New OIDC users also get a personal workspace without waiting for a restart.
        db.execute('INSERT INTO work_expense_workspaces VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',
                   (actor.user_id, 'My expenses', int(time.time())))
        db.execute('INSERT INTO work_expense_members VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',
                   (actor.user_id, actor.user_id, int(time.time())))
        selected = actor.workspace_id or actor.user_id
        row = db.execute('''SELECT w.id,w.name FROM work_expense_workspaces w JOIN work_expense_members m ON m.workspace_id=w.id
            WHERE w.id=%s AND m.user_id=%s FOR ''' + ('UPDATE' if manage or write else 'SHARE') + ' OF w',
            (selected, actor.user_id)).fetchone()
        if not row:
            raise ConversationError(404, 'Expense workspace not found or access has been removed')
        if manage and str(row['id']) != str(actor.user_id):
            raise ConversationError(403, 'Only the workspace owner can manage sharing')
        return str(row['id'])

    def workspaces(self, user, email=None):
        actor = self.actor(user)
        with self.sessions.connect() as db:
            self.scope(db, ExpenseActor(actor.user_id))
            rows = db.execute('''SELECT w.id,w.name,w.created_at FROM work_expense_workspaces w
                JOIN work_expense_members m ON m.workspace_id=w.id WHERE m.user_id=%s ORDER BY w.created_at,w.id''',
                (actor.user_id,)).fetchall()
            invites = db.execute('''SELECT i.id,w.name,i.expires_at FROM work_expense_invites i JOIN work_expense_workspaces w ON w.id=i.workspace_id
                WHERE i.email=%s AND i.status='pending' AND i.expires_at>%s ORDER BY i.created_at''',
                (email, int(time.time()))).fetchall() if email else []
            return dict(workspaces=[dict(id=str(row['id']),name=row['name'],role='owner' if str(row['id'])==actor.user_id else 'member') for row in rows],
                        invitations=[dict(id=str(row['id']),name=row['name'],expires_at=row['expires_at']) for row in invites])

    def sharing(self, user):
        actor = self.actor(user)
        with self.sessions.connect() as db:
            workspace = self.scope(db, actor)
            name = db.execute('SELECT name FROM work_expense_workspaces WHERE id=%s', (workspace,)).fetchone()['name']
            members = db.execute('''SELECT u.id,u.display_name FROM work_expense_members m JOIN work_users u ON u.id=m.user_id
                WHERE m.workspace_id=%s ORDER BY m.joined_at,u.id''', (workspace,)).fetchall()
            owner = workspace == actor.user_id
            invitations = db.execute('''SELECT id,email,expires_at FROM work_expense_invites
                WHERE workspace_id=%s AND status='pending' AND expires_at>%s ORDER BY created_at''',
                (workspace, int(time.time()))).fetchall() if owner else []
            return dict(id=workspace,name=name,role='owner' if owner else 'member',
                        members=[dict(id=str(row['id']),name=row['display_name'],role='owner' if str(row['id'])==workspace else 'member') for row in members],
                        invitations=[dict(id=str(row['id']),email=row['email'],expires_at=row['expires_at']) for row in invitations])

    def rename(self, user, name):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            db.execute('UPDATE work_expense_workspaces SET name=%s WHERE id=%s', (name, workspace))

    def invite(self, user, email):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            present = db.execute('''SELECT 1 FROM work_expense_members m JOIN work_users u ON u.id=m.user_id
                WHERE m.workspace_id=%s AND lower(u.email)=%s''', (workspace,email)).fetchone()
            if present:
                raise ConversationError(409, 'This person is already a member')
            count = db.execute('SELECT count(*) AS n FROM work_expense_members WHERE workspace_id=%s', (workspace,)).fetchone()['n']
            pending = db.execute("SELECT count(*) AS n FROM work_expense_invites WHERE workspace_id=%s AND status='pending' AND expires_at>%s", (workspace,int(time.time()))).fetchone()['n']
            if count+pending >= 25:
                raise ConversationError(409, 'This workspace supports up to 25 members and pending invitations')
            identifier = str(uuid4())
            db.execute('''INSERT INTO work_expense_invites VALUES (%s,%s,%s,'pending',%s,%s)
                ON CONFLICT(workspace_id,email) DO UPDATE SET id=EXCLUDED.id,status='pending',created_at=EXCLUDED.created_at,expires_at=EXCLUDED.expires_at''',
                (identifier,workspace,email,int(time.time()),int(time.time())+7*86400))
            return dict(id=identifier)

    def accept(self, user, identifier, verified_email):
        if not verified_email:
            raise ConversationError(403, 'Sign out and sign in with a verified email address to accept invitations')
        actor = self.actor(user)
        with self.sessions.connect() as db:
            row = db.execute('''SELECT w.id FROM work_expense_workspaces w JOIN work_expense_invites i ON i.workspace_id=w.id
                WHERE i.id=%s AND i.email=%s AND i.status='pending' AND i.expires_at>%s FOR UPDATE OF w''',
                (identifier,verified_email,int(time.time()))).fetchone()
            if not row:
                raise ConversationError(404, 'Invitation not found, expired or no longer available')
            workspace = str(row['id'])
            # Recheck under the workspace lock so cancel/remove and accept are serialized.
            valid = db.execute("SELECT 1 FROM work_expense_invites WHERE id=%s AND email=%s AND status='pending' AND expires_at>%s",
                               (identifier,verified_email,int(time.time()))).fetchone()
            if not valid:
                raise ConversationError(404, 'Invitation is no longer available')
            db.execute('INSERT INTO work_expense_members VALUES (%s,%s,%s) ON CONFLICT DO NOTHING', (workspace,actor.user_id,int(time.time())))
            db.execute("UPDATE work_expense_invites SET status='accepted' WHERE id=%s", (identifier,))
            return dict(workspace_id=workspace)

    def remove_member(self, user, member):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            if str(member)==workspace:
                raise ConversationError(409, 'The owner cannot be removed')
            db.execute('DELETE FROM work_expense_members WHERE workspace_id=%s AND user_id=%s', (workspace,member))

    def cancel_invite(self, user, identifier):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            result = db.execute("UPDATE work_expense_invites SET status='revoked' WHERE id=%s AND workspace_id=%s AND status='pending'", (identifier,workspace))
            if not result.rowcount:
                raise ConversationError(404, 'Pending invitation not found')

    def lock(self,db,user):
        return self.scope(db,user,write=True)


    def audit(self,db,user,workspace,action,identifier,before=None):
        db.execute('INSERT INTO work_expense_audit VALUES (%s,%s,%s,%s,%s,%s,%s)',(str(uuid4()),workspace,self.actor(user).user_id,action,identifier,Jsonb(before) if before else None,int(time.time())))
    def record(self,db,workspace,identifier):
        row=db.execute('SELECT * FROM work_expenses WHERE id=%s AND workspace_id=%s AND active',(identifier,workspace)).fetchone()
        if not row:raise ConversationError(404,'Expense not found')
        return row
    def listing(self,user,month):
        with self.sessions.connect() as db:
            workspace=self.scope(db,user)
            rows=db.execute("SELECT e.*,f.original_name AS file_name,octet_length(f.content) AS file_size FROM work_expenses e LEFT JOIN work_expense_files f ON f.expense_id=e.id WHERE e.workspace_id=%s AND e.active AND left(e.data->>'day',7)=%s ORDER BY e.data->>'day' DESC,e.id",(workspace,month)).fetchall()
            categories={};payers={};total=0
            for row in rows:
                value=row['data'];cents=value['amount_cents'];total+=cents
                categories[value['category']]=categories.get(value['category'],0)+cents
                payers[value['paid_by']]=payers.get(value['paid_by'],0)+cents
            return dict(month=month,currency='EUR',today=today().isoformat(),expenses=[serialize(x) for x in rows],total_cents=total,by_category=categories,by_payer=payers,categories=CATEGORIES)
    def save(self,user,value,identifier=None):
        file=supporting_document(value.attachment) if value.attachment else None
        data=value.model_dump(mode='json',exclude={'revision','request_id','attachment','remove_attachment'})
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);old=None
            if identifier:
                old=self.record(db,workspace,identifier)
                if old['revision']!=value.revision:raise ConversationError(409,'Expense changed. Reload before saving')
            else:
                existing=db.execute('SELECT * FROM work_expenses WHERE workspace_id=%s AND request_id=%s',(workspace,value.request_id)).fetchone()
                if existing:
                    stored=db.execute('SELECT sha256 FROM work_expense_files WHERE expense_id=%s',(existing['id'],)).fetchone()
                    if not existing['active'] or existing['revision'] or existing['data']!=data or (stored['sha256'] if stored else None)!=(file['sha256'] if file else None):raise ConversationError(409,'This request was already saved with different details')
                    return dict(id=str(existing['id']))
                count=db.execute('SELECT count(*) AS n FROM work_expenses WHERE workspace_id=%s AND active',(workspace,)).fetchone()['n']
                if count>=10000:raise ConversationError(409,'This workspace has reached its 10,000 expense limit')
                identifier=str(uuid4())
            if file:
                used=db.execute('SELECT coalesce(sum(octet_length(f.content)),0) AS size FROM work_expense_files f JOIN work_expenses e ON e.id=f.expense_id WHERE e.workspace_id=%s AND e.id<>%s',(workspace,identifier)).fetchone()['size']
                if used+len(file['content'])>100*1024*1024:raise ConversationError(409,'This workspace has reached its 100 MB document limit')
            actor=self.actor(user).user_id
            if old:
                self.audit(db,user,workspace,'edit',identifier,old['data'])
                db.execute('UPDATE work_expenses SET data=%s,revision=revision+1,updated_by=%s WHERE id=%s',(Jsonb(data),actor,identifier))
            else:
                db.execute('INSERT INTO work_expenses(id,workspace_id,request_id,data,created_by,updated_by) VALUES (%s,%s,%s,%s,%s,%s)',(identifier,workspace,value.request_id,Jsonb(data),actor,actor));self.audit(db,user,workspace,'create',identifier)
            if file:
                db.execute('INSERT INTO work_expense_files VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(expense_id) DO UPDATE SET content=EXCLUDED.content,mime=EXCLUDED.mime,extension=EXCLUDED.extension,original_name=EXCLUDED.original_name,sha256=EXCLUDED.sha256',(identifier,file['content'],file['mime'],file['extension'],file['original_name'],file['sha256']))
                self.audit(db,user,workspace,'save_document',identifier)
            elif value.remove_attachment:
                db.execute('DELETE FROM work_expense_files WHERE expense_id=%s',(identifier,));self.audit(db,user,workspace,'remove_document',identifier)
            return dict(id=str(identifier))
    def remove(self,user,identifier,revision):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);old=self.record(db,workspace,identifier)
            if old['revision']!=revision:raise ConversationError(409,'Expense changed. Reload before removing')
            self.audit(db,user,workspace,'remove',identifier,old['data'])
            db.execute('UPDATE work_expenses SET active=false,revision=revision+1 WHERE id=%s',(identifier,))
            db.execute('DELETE FROM work_expense_files WHERE expense_id=%s',(identifier,))
    def document(self,user,identifier):
        with self.sessions.connect() as db:
            workspace=self.scope(db,user);self.record(db,workspace,identifier)
            row=db.execute('SELECT content,extension FROM work_expense_files WHERE expense_id=%s',(identifier,)).fetchone()
            if not row:raise ConversationError(404,'Supporting document not found')
            return bytes(row['content']),'expense-'+str(identifier)+'.'+row['extension']
    def export(self,user,month):
        data=self.listing(user,month);output=StringIO(newline='');writer=csv.writer(output)
        writer.writerow(['Date','Amount EUR','Category','Merchant','Paid by','Note'])
        def safe(value):return "'"+value if value.lstrip().startswith(('=','+','-','@')) or any(x in value for x in ('\t','\r','\n')) else value
        for row in data['expenses']:
            writer.writerow([row['day'],f"{row['amount_cents']//100}.{row['amount_cents']%100:02d}",*[safe(row[key]) for key in ('category','merchant','paid_by','note')]])
        return ('\ufeff'+output.getvalue()).encode('utf-8')
