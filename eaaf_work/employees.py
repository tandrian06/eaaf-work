"""Employee records and working time. No payroll or statutory calculations."""
import hashlib,json,time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal,ROUND_HALF_UP
from typing import Literal
from uuid import uuid4
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictBool,model_validator
from psycopg.types.json import Jsonb
from .conversations import ConversationError
from .rentals import today

@dataclass(frozen=True)
class EmployeeActor:
    user_id: str
    workspace_id: str | None=None

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
class EmployeeInput(Input):
    first_name: str=Field(min_length=1,max_length=100)
    last_name: str=Field(min_length=1,max_length=100)
    address: str=Field(min_length=1,max_length=600)
    job_type: str=Field(min_length=1,max_length=100)
    start_date: date
    default_daily_minutes: StrictInt=Field(default=480,ge=1,le=1440)
    kilometre_unit_cents: StrictInt=Field(default=0,ge=0,le=100000000)
    default_daily_kilometres: Decimal=Field(default=Decimal('0'),ge=0,le=100000,decimal_places=2)
class ScheduleInput(Input):
    default_daily_minutes: StrictInt=Field(ge=1,le=1440)
    kilometre_unit_cents: StrictInt | None=Field(default=None,ge=0,le=100000000)
    default_daily_kilometres: Decimal | None=Field(default=None,ge=0,le=100000,decimal_places=2)
    revision: StrictInt=Field(ge=0)
class CalendarDay(Input):
    day: date
    minutes: StrictInt=Field(ge=1,le=1440)
class DailyMileage(Input):
    day: date
    quantity: Decimal=Field(ge=0,le=100000,decimal_places=2)
    automatic_presence: StrictBool=False
class WeekdayDefault(Input):
    weekday: StrictInt=Field(ge=0,le=6)
    minutes: StrictInt=Field(ge=0,le=1440)
    kilometres: Decimal=Field(ge=0,le=100000,decimal_places=2)
class WeekdayDefaultsInput(Input):
    days: list[WeekdayDefault]=Field(min_length=7,max_length=7)
    revision: StrictInt=Field(ge=0)
    @model_validator(mode='after')
    def unique_days(self):
        if {x.weekday for x in self.days}!=set(range(7)):raise ValueError('Configure Monday through Sunday once each')
        return self
class CalendarInput(Input):
    month: str=Field(pattern=r'^20\d{2}-(0[1-9]|1[0-2])$')
    fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    days: list[CalendarDay]=Field(max_length=31)
    mileage_updates: list[DailyMileage]=Field(default_factory=list,max_length=31)
    settings_revision: StrictInt | None=Field(default=None,ge=0)
    scope_day: date | None=None
    clear_automatic_mileage: StrictBool=False
    @model_validator(mode='after')
    def dates(self):
        if len({x.day for x in self.days})!=len(self.days):raise ValueError('Select each day only once')
        if any(x.day.isoformat()[:7]!=self.month or x.day>today() for x in self.days):raise ValueError('Select past or current dates within the displayed month')
        if len({x.day for x in self.mileage_updates})!=len(self.mileage_updates):raise ValueError('Update each mileage date only once')
        if any(x.day.isoformat()[:7]!=self.month or x.day>today() for x in self.mileage_updates):raise ValueError('Mileage must use past or current dates within the displayed month')
        if self.scope_day:
            if self.scope_day.isoformat()[:7]!=self.month or self.scope_day>today():raise ValueError('Choose a past or current date within this month')
            if any(x.day!=self.scope_day for x in [*self.days,*self.mileage_updates]):raise ValueError('A daily save can change only its selected date')
        if self.clear_automatic_mileage and (not self.scope_day or self.days or self.mileage_updates):raise ValueError('Automatic mileage is cleared only when removing that day’s presence')
        return self
class RateInput(Input):
    effective_on: date
    hourly_cents: StrictInt=Field(ge=1,le=1000000)
    basis: Literal['gross','net']
class RateCorrectionInput(Input):
    hourly_cents: StrictInt=Field(ge=1,le=1000000)
    basis: Literal['gross','net']
    revision: StrictInt=Field(ge=0)
class EntryInput(Input):
    day: date
    kind: Literal['work','absence','leave']
    start: str | None=Field(default=None,pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    end: str | None=Field(default=None,pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    break_minutes: StrictInt=Field(default=0,ge=0,le=1439)
    duration_minutes: StrictInt | None=Field(default=None,ge=1,le=1440)
    note: str=Field(default='',max_length=300)
    revision: StrictInt=Field(default=0,ge=0)
    @model_validator(mode='after')
    def times(self):
        if self.day>today():raise ValueError('Record time already worked; future attendance is not supported')
        if self.kind=='work':
            if self.duration_minutes is not None:
                if self.start or self.end or self.break_minutes:raise ValueError('Use either daily hours or start/end times')
                return self
            if not self.start or not self.end:raise ValueError('Enter start and end times')
            if self.end<=self.start:raise ValueError('End must be after start on the same day; split overnight shifts')
            if self.break_minutes>=minutes(self.end)-minutes(self.start):raise ValueError('Break must be shorter than the shift')
        elif self.start or self.end or self.break_minutes or self.duration_minutes:raise ValueError('Absence and leave use a date only; they do not calculate pay')
        return self
class AllowanceInput(Input):
    day: date | None=None
    month: str | None=Field(default=None,pattern=r'^20\d{2}-(0[1-9]|1[0-2])$')
    kind: Literal['kilometres','fixed','expense']
    quantity: Decimal=Field(gt=0,le=100000,decimal_places=2)
    unit_cents: StrictInt=Field(ge=0,le=100000000)
    note: str=Field(min_length=1,max_length=300)
    revision: StrictInt=Field(default=0,ge=0)
    @model_validator(mode='after')
    def validate_amount(self):
        if (self.day is None)==(self.month is None):raise ValueError('Choose either a monthly expense or a dated expense')
        if self.day and self.day>today():raise ValueError('Enter the actual expense date')
        if self.month and self.month>today().strftime('%Y-%m'):raise ValueError('Choose a past or current expense month')
        if self.kind!='kilometres' and self.quantity!=1:raise ValueError('Fixed allowances and expenses use quantity 1')
        if self.kind!='kilometres' and self.unit_cents==0:raise ValueError('Enter a positive expense or allowance amount')
        return self
class PaymentInput(Input):
    paid_on: date
    fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    @model_validator(mode='after')
    def actual(self):
        if not date(2000,1,1)<=self.paid_on<=today():raise ValueError('Enter the actual payment date')
        return self

def minutes(value):
    h,m=map(int,value.split(':'));return h*60+m
def rounded(value):return int(Decimal(value).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
def serialize(row):return dict(id=str(row['id']),**row['data'],revision=row['revision'],active=row['active'])

class Employees:
    def __init__(self,sessions):self.sessions=sessions
    def initialize(self):
        with self.sessions.connect() as db:
            db.execute('SELECT pg_advisory_xact_lock(1161904454,9)')
            db.execute("""
                CREATE TABLE IF NOT EXISTS work_employee_workspaces (id UUID PRIMARY KEY REFERENCES work_users(id) ON DELETE CASCADE,name TEXT NOT NULL,created_at BIGINT NOT NULL);
                CREATE TABLE IF NOT EXISTS work_employee_members (workspace_id UUID NOT NULL REFERENCES work_employee_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,user_id UUID NOT NULL REFERENCES work_users(id) ON DELETE CASCADE,joined_at BIGINT NOT NULL,PRIMARY KEY(workspace_id,user_id));
                CREATE INDEX IF NOT EXISTS work_employee_members_user ON work_employee_members(user_id);
                CREATE TABLE IF NOT EXISTS work_employee_invites (id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_employee_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,email TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('pending','accepted','revoked')),created_at BIGINT NOT NULL,expires_at BIGINT NOT NULL,UNIQUE(workspace_id,email));
                CREATE TABLE IF NOT EXISTS work_employee_types (workspace_id UUID NOT NULL REFERENCES work_employee_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,name TEXT NOT NULL,PRIMARY KEY(workspace_id,name));
                CREATE TABLE IF NOT EXISTS work_employees (id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_employee_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,data JSONB NOT NULL,active BOOLEAN NOT NULL DEFAULT true,revision BIGINT NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS work_employees_workspace ON work_employees(workspace_id);
                CREATE TABLE IF NOT EXISTS work_employee_rates (id UUID PRIMARY KEY,employee_id UUID NOT NULL REFERENCES work_employees(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,effective_on DATE NOT NULL,hourly_cents INTEGER NOT NULL CHECK(hourly_cents>0),basis TEXT NOT NULL CHECK(basis IN ('gross','net')),created_by UUID REFERENCES work_users(id) ON DELETE SET NULL,UNIQUE(employee_id,effective_on));
                ALTER TABLE work_employee_rates ADD COLUMN IF NOT EXISTS revision BIGINT NOT NULL DEFAULT 0;
                CREATE TABLE IF NOT EXISTS work_employee_records (id UUID PRIMARY KEY,employee_id UUID NOT NULL REFERENCES work_employees(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,category TEXT NOT NULL CHECK(category IN ('time','allowance')),data JSONB NOT NULL,revision BIGINT NOT NULL DEFAULT 0,active BOOLEAN NOT NULL DEFAULT true,created_by UUID REFERENCES work_users(id) ON DELETE SET NULL,updated_by UUID REFERENCES work_users(id) ON DELETE SET NULL);
                CREATE INDEX IF NOT EXISTS work_employee_records_employee ON work_employee_records(employee_id);
                CREATE TABLE IF NOT EXISTS work_employee_payments (employee_id UUID NOT NULL REFERENCES work_employees(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,month TEXT NOT NULL,paid_on DATE NOT NULL,snapshot JSONB NOT NULL,fingerprint TEXT NOT NULL,recorded_by UUID REFERENCES work_users(id) ON DELETE SET NULL,PRIMARY KEY(employee_id,month));
                CREATE TABLE IF NOT EXISTS work_employee_audit (id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_employee_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,actor_id UUID REFERENCES work_users(id) ON DELETE SET NULL,action TEXT NOT NULL,record_id UUID NOT NULL,before_data JSONB,created_at BIGINT NOT NULL);
            """)

    @staticmethod
    def actor(user):
        return user if isinstance(user, EmployeeActor) else EmployeeActor(str(user))

    def scope(self, db, user, manage=False, write=False):
        actor = self.actor(user)
        # New OIDC users also get a personal workspace without waiting for a restart.
        db.execute('INSERT INTO work_employee_workspaces VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',
                   (actor.user_id, 'My employees', int(time.time())))
        db.execute('INSERT INTO work_employee_members VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',
                   (actor.user_id, actor.user_id, int(time.time())))
        selected = actor.workspace_id or actor.user_id
        row = db.execute('''SELECT w.id,w.name FROM work_employee_workspaces w JOIN work_employee_members m ON m.workspace_id=w.id
            WHERE w.id=%s AND m.user_id=%s FOR ''' + ('UPDATE' if manage or write else 'SHARE') + ' OF w',
            (selected, actor.user_id)).fetchone()
        if not row:
            raise ConversationError(404, 'Employee workspace not found or access has been removed')
        if manage and str(row['id']) != str(actor.user_id):
            raise ConversationError(403, 'Only the workspace owner can manage sharing')
        return str(row['id'])

    def workspaces(self, user, email=None):
        actor = self.actor(user)
        with self.sessions.connect() as db:
            self.scope(db, EmployeeActor(actor.user_id))
            rows = db.execute('''SELECT w.id,w.name,w.created_at FROM work_employee_workspaces w
                JOIN work_employee_members m ON m.workspace_id=w.id WHERE m.user_id=%s ORDER BY w.created_at,w.id''',
                (actor.user_id,)).fetchall()
            invites = db.execute('''SELECT i.id,w.name,i.expires_at FROM work_employee_invites i JOIN work_employee_workspaces w ON w.id=i.workspace_id
                WHERE i.email=%s AND i.status='pending' AND i.expires_at>%s ORDER BY i.created_at''',
                (email, int(time.time()))).fetchall() if email else []
            return dict(workspaces=[dict(id=str(row['id']),name=row['name'],role='owner' if str(row['id'])==actor.user_id else 'member') for row in rows],
                        invitations=[dict(id=str(row['id']),name=row['name'],expires_at=row['expires_at']) for row in invites])

    def sharing(self, user):
        actor = self.actor(user)
        with self.sessions.connect() as db:
            workspace = self.scope(db, actor)
            name = db.execute('SELECT name FROM work_employee_workspaces WHERE id=%s', (workspace,)).fetchone()['name']
            members = db.execute('''SELECT u.id,u.display_name FROM work_employee_members m JOIN work_users u ON u.id=m.user_id
                WHERE m.workspace_id=%s ORDER BY m.joined_at,u.id''', (workspace,)).fetchall()
            owner = workspace == actor.user_id
            invitations = db.execute('''SELECT id,email,expires_at FROM work_employee_invites
                WHERE workspace_id=%s AND status='pending' AND expires_at>%s ORDER BY created_at''',
                (workspace, int(time.time()))).fetchall() if owner else []
            return dict(id=workspace,name=name,role='owner' if owner else 'member',
                        members=[dict(id=str(row['id']),name=row['display_name'],role='owner' if str(row['id'])==workspace else 'member') for row in members],
                        invitations=[dict(id=str(row['id']),email=row['email'],expires_at=row['expires_at']) for row in invitations])

    def rename(self, user, name):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            db.execute('UPDATE work_employee_workspaces SET name=%s WHERE id=%s', (name, workspace))

    def invite(self, user, email):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            present = db.execute('''SELECT 1 FROM work_employee_members m JOIN work_users u ON u.id=m.user_id
                WHERE m.workspace_id=%s AND lower(u.email)=%s''', (workspace,email)).fetchone()
            if present:
                raise ConversationError(409, 'This person is already a member')
            count = db.execute('SELECT count(*) AS n FROM work_employee_members WHERE workspace_id=%s', (workspace,)).fetchone()['n']
            pending = db.execute("SELECT count(*) AS n FROM work_employee_invites WHERE workspace_id=%s AND status='pending' AND expires_at>%s", (workspace,int(time.time()))).fetchone()['n']
            if count+pending >= 25:
                raise ConversationError(409, 'This workspace supports up to 25 members and pending invitations')
            identifier = str(uuid4())
            db.execute('''INSERT INTO work_employee_invites VALUES (%s,%s,%s,'pending',%s,%s)
                ON CONFLICT(workspace_id,email) DO UPDATE SET id=EXCLUDED.id,status='pending',created_at=EXCLUDED.created_at,expires_at=EXCLUDED.expires_at''',
                (identifier,workspace,email,int(time.time()),int(time.time())+7*86400))
            return dict(id=identifier)

    def accept(self, user, identifier, verified_email):
        if not verified_email:
            raise ConversationError(403, 'Sign out and sign in with a verified email address to accept invitations')
        actor = self.actor(user)
        with self.sessions.connect() as db:
            row = db.execute('''SELECT w.id FROM work_employee_workspaces w JOIN work_employee_invites i ON i.workspace_id=w.id
                WHERE i.id=%s AND i.email=%s AND i.status='pending' AND i.expires_at>%s FOR UPDATE OF w''',
                (identifier,verified_email,int(time.time()))).fetchone()
            if not row:
                raise ConversationError(404, 'Invitation not found, expired or no longer available')
            workspace = str(row['id'])
            # Recheck under the workspace lock so cancel/remove and accept are serialized.
            valid = db.execute("SELECT 1 FROM work_employee_invites WHERE id=%s AND email=%s AND status='pending' AND expires_at>%s",
                               (identifier,verified_email,int(time.time()))).fetchone()
            if not valid:
                raise ConversationError(404, 'Invitation is no longer available')
            db.execute('INSERT INTO work_employee_members VALUES (%s,%s,%s) ON CONFLICT DO NOTHING', (workspace,actor.user_id,int(time.time())))
            db.execute("UPDATE work_employee_invites SET status='accepted' WHERE id=%s", (identifier,))
            return dict(workspace_id=workspace)

    def remove_member(self, user, member):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            if str(member)==workspace:
                raise ConversationError(409, 'The owner cannot be removed')
            db.execute('DELETE FROM work_employee_members WHERE workspace_id=%s AND user_id=%s', (workspace,member))

    def cancel_invite(self, user, identifier):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            result = db.execute("UPDATE work_employee_invites SET status='revoked' WHERE id=%s AND workspace_id=%s AND status='pending'", (identifier,workspace))
            if not result.rowcount:
                raise ConversationError(404, 'Pending invitation not found')

    def lock(self,db,user):
        return self.scope(db,user,write=True)

    def employee(self,db,workspace,identifier,active=False):
        row=db.execute('SELECT * FROM work_employees WHERE id=%s AND workspace_id=%s',(identifier,workspace)).fetchone()
        if not row or (active and not row['active']):raise ConversationError(404,'Employee not found or archived')
        return row

    def audit(self,db,user,workspace,action,identifier,before=None):
        db.execute('INSERT INTO work_employee_audit VALUES (%s,%s,%s,%s,%s,%s,%s)',
            (str(uuid4()),workspace,self.actor(user).user_id,action,identifier,Jsonb(before) if before else None,int(time.time())))

    def listing(self,user):
        with self.sessions.connect() as db:
            workspace=self.scope(db,user)
            rows=db.execute('SELECT * FROM work_employees WHERE workspace_id=%s ORDER BY data->>\'last_name\',id',(workspace,)).fetchall()
            types=db.execute('SELECT name FROM work_employee_types WHERE workspace_id=%s ORDER BY name',(workspace,)).fetchall()
            return dict(employees=[serialize(x) for x in rows],job_types=sorted(set(['Childcare','Housekeeping','Gardening','Home assistance']+[x['name'] for x in types])),currency='EUR',today=today().isoformat())

    def save_employee(self,user,value,identifier=None,revision=0):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);data=value.model_dump(mode='json')
            if identifier:
                old=self.employee(db,workspace,identifier,True)
                if 'default_daily_minutes' not in value.model_fields_set:
                    data['default_daily_minutes']=old['data'].get('default_daily_minutes',480)
                if 'kilometre_unit_cents' not in value.model_fields_set:
                    data['kilometre_unit_cents']=old['data'].get('kilometre_unit_cents',0)
                if 'default_daily_kilometres' not in value.model_fields_set:
                    data['default_daily_kilometres']=old['data'].get('default_daily_kilometres','0')
                if 'weekday_defaults' in old['data']:data['weekday_defaults']=old['data']['weekday_defaults']
                if old['revision']!=revision:raise ConversationError(409,'Employee changed. Reload before saving')
                # Identity corrections do not change attendance or the immutable rate history.
                first=db.execute("SELECT min(data->>'day') AS day FROM work_employee_records WHERE employee_id=%s AND active",(identifier,)).fetchone()['day']
                rate=db.execute('SELECT min(effective_on) AS day FROM work_employee_rates WHERE employee_id=%s',(identifier,)).fetchone()['day']
                first_month=db.execute("SELECT min(data->>'month') AS month FROM work_employee_records WHERE employee_id=%s AND active",(identifier,)).fetchone()['month']
                if (first and data['start_date']>first) or (rate and value.start_date>rate) or (first_month and data['start_date'][:7]>first_month):raise ConversationError(409,'Start date cannot follow recorded time, expenses or an existing rate')
                self.audit(db,user,workspace,'edit_employee',identifier,old['data'])
                db.execute('UPDATE work_employees SET data=%s,revision=revision+1 WHERE id=%s',(Jsonb(data),identifier))
            else:
                identifier=str(uuid4());db.execute('INSERT INTO work_employees (id,workspace_id,data) VALUES (%s,%s,%s)',(identifier,workspace,Jsonb(data)))
            db.execute('INSERT INTO work_employee_types VALUES (%s,%s) ON CONFLICT DO NOTHING',(workspace,value.job_type))
            return serialize(self.employee(db,workspace,identifier))

    def archive(self,user,identifier,revision):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);row=self.employee(db,workspace,identifier,True)
            if row['revision']!=revision:raise ConversationError(409,'Employee changed. Reload first')
            db.execute('UPDATE work_employees SET active=false,revision=revision+1 WHERE id=%s',(identifier,))
            self.audit(db,user,workspace,'archive_employee',identifier)

    def rate(self,user,identifier,value):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);employee=self.employee(db,workspace,identifier,True)
            latest=db.execute('SELECT max(effective_on) AS day FROM work_employee_rates WHERE employee_id=%s',(identifier,)).fetchone()['day']
            recorded=db.execute("SELECT max(data->>'day') AS day FROM work_employee_records WHERE employee_id=%s AND category='time' AND active",(identifier,)).fetchone()['day']
            if value.effective_on<date.fromisoformat(employee['data']['start_date']):raise ConversationError(422,'Rate cannot start before employment')
            if (latest and value.effective_on<=latest) or (recorded and value.effective_on.isoformat()<=recorded):
                raise ConversationError(409,'New rates must start after existing rates and recorded attendance. Earlier rates remain unchanged')
            db.execute('INSERT INTO work_employee_rates (id,employee_id,effective_on,hourly_cents,basis,created_by) VALUES (%s,%s,%s,%s,%s,%s)',(str(uuid4()),identifier,value.effective_on,value.hourly_cents,value.basis,self.actor(user).user_id))
            self.audit(db,user,workspace,'add_rate',identifier)

    def correct_rate(self,user,identifier,rate_id,value):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);self.employee(db,workspace,identifier,True)
            row=db.execute('SELECT * FROM work_employee_rates WHERE id=%s AND employee_id=%s',(rate_id,identifier)).fetchone()
            if not row:raise ConversationError(404,'Hourly rate not found')
            if row['revision']!=value.revision:raise ConversationError(409,'Hourly rate changed. Reload before correcting')
            self.audit(db,user,workspace,'correct_hourly_rate',str(rate_id),dict(effective_on=row['effective_on'].isoformat(),hourly_cents=row['hourly_cents'],basis=row['basis'],revision=row['revision']))
            db.execute('UPDATE work_employee_rates SET hourly_cents=%s,basis=%s,revision=revision+1 WHERE id=%s',(value.hourly_cents,value.basis,rate_id))

    def save_record(self,user,identifier,value,category,record_id=None):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);employee=self.employee(db,workspace,identifier,True)
            if value.day and value.day<date.fromisoformat(employee['data']['start_date']):raise ConversationError(422,'Date precedes employment start')
            if category=='allowance' and value.month and value.month<employee['data']['start_date'][:7]:raise ConversationError(422,'Expense month precedes employment start')
            data=value.model_dump(mode='json',exclude={'revision'},exclude_none=True);old=None
            if record_id:
                old=db.execute('SELECT * FROM work_employee_records WHERE id=%s AND employee_id=%s AND category=%s AND active',(record_id,identifier,category)).fetchone()
                if not old:raise ConversationError(404,'Entry not found')
                if old['revision']!=value.revision:raise ConversationError(409,'Entry changed. Reload before correcting')
            if category=='time':
                rates=db.execute('SELECT * FROM work_employee_rates WHERE employee_id=%s AND effective_on<=%s ORDER BY effective_on DESC LIMIT 1',(identifier,value.day)).fetchone()
                if value.kind=='work' and not rates:raise ConversationError(422,'Add an hourly rate covering this date first')
                peers=db.execute("SELECT id,data FROM work_employee_records WHERE employee_id=%s AND category='time' AND active AND data->>'day'=%s",(identifier,value.day.isoformat())).fetchall()
                for peer in peers:
                    if record_id and str(peer['id'])==str(record_id):continue
                    other=peer['data']
                    if value.kind!='work' or other['kind']!='work' or value.duration_minutes is not None or other.get('duration_minutes') is not None or (value.start<other['end'] and value.end>other['start']):
                        raise ConversationError(409,'Time overlaps an existing entry or absence on this day')
                data['minutes']=(value.duration_minutes if value.duration_minutes is not None else minutes(value.end)-minutes(value.start)-value.break_minutes) if value.kind=='work' else 0
                data['hourly_cents']=rates['hourly_cents'] if value.kind=='work' else 0
                data['basis']=rates['basis'] if value.kind=='work' else None
                data['amount_cents']=rounded(Decimal(data['minutes'])*data['hourly_cents']/60)
            else:data['amount_cents']=rounded(value.quantity*value.unit_cents)
            if old:
                self.audit(db,user,workspace,'correct_'+category,str(record_id),old['data'])
                db.execute('UPDATE work_employee_records SET data=%s,revision=revision+1,updated_by=%s WHERE id=%s',(Jsonb(data),self.actor(user).user_id,record_id))
            else:
                record_id=str(uuid4());db.execute('INSERT INTO work_employee_records (id,employee_id,category,data,created_by,updated_by) VALUES (%s,%s,%s,%s,%s,%s)',(record_id,identifier,category,Jsonb(data),self.actor(user).user_id,self.actor(user).user_id))
            return dict(id=str(record_id))

    def schedule(self,user,identifier,value):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);employee=self.employee(db,workspace,identifier,True)
            if employee['revision']!=value.revision:raise ConversationError(409,'Employee changed. Reload before saving the daily hours')
            data=dict(employee['data'],default_daily_minutes=value.default_daily_minutes)
            if value.kilometre_unit_cents is not None:data['kilometre_unit_cents']=value.kilometre_unit_cents
            if value.default_daily_kilometres is not None:data['default_daily_kilometres']=str(value.default_daily_kilometres)
            self.audit(db,user,workspace,'change_attendance_defaults',identifier,employee['data'])
            db.execute('UPDATE work_employees SET data=%s,revision=revision+1 WHERE id=%s',(Jsonb(data),identifier))

    def weekday_defaults(self,user,identifier,value):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);employee=self.employee(db,workspace,identifier,True)
            if employee['revision']!=value.revision:raise ConversationError(409,'Employee settings changed. Reload before saving the week template')
            data=dict(employee['data'],weekday_defaults=[x.model_dump(mode='json') for x in value.days])
            self.audit(db,user,workspace,'change_weekday_defaults',identifier,employee['data'])
            db.execute('UPDATE work_employees SET data=%s,revision=revision+1 WHERE id=%s',(Jsonb(data),identifier))

    def calendar(self,user,identifier,value):
        """One atomic monthly presence update; retain unchanged shifts and all allowances."""
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);employee=self.employee(db,workspace,identifier,True)
            summary=self.summary(db,workspace,identifier,value.month)
            if value.settings_revision is not None and value.settings_revision!=employee['revision']:raise ConversationError(409,'Employee defaults changed. Reload before saving attendance or mileage')
            if summary['fingerprint']!=value.fingerprint:raise ConversationError(409,'Attendance or allowances changed. Reload the month before saving')
            desired={x.day.isoformat():x.minutes for x in value.days};existing={};blocked=set()
            for row in summary['time_entries']:
                if row['kind']=='work':existing.setdefault(row['day'],[]).append(row)
                else:blocked.add(row['day'])
            if value.scope_day:
                target=value.scope_day.isoformat()
                desired={**{day:sum(x['minutes'] for x in rows) for day,rows in existing.items() if day!=target},**desired}
            if blocked & desired.keys():raise ConversationError(409,'Remove the absence or leave entry before marking this date present')
            if any(day<employee['data']['start_date'] for day in desired):raise ConversationError(422,'A selected date precedes employment')
            for day in sorted(existing.keys()|desired.keys()):
                previous=existing.get(day,[]);wanted=desired.get(day,0)
                if sum(x['minutes'] for x in previous)==wanted:continue
                for row in previous:
                    self.audit(db,user,workspace,'calendar_replace_time',row['id'],row)
                    db.execute('UPDATE work_employee_records SET active=false,revision=revision+1,updated_by=%s WHERE id=%s',(self.actor(user).user_id,row['id']))
                if wanted:
                    rate=db.execute('SELECT hourly_cents,basis FROM work_employee_rates WHERE employee_id=%s AND effective_on<=%s ORDER BY effective_on DESC LIMIT 1',(identifier,day)).fetchone()
                    if not rate:raise ConversationError(422,'Add an hourly rate covering '+day+' before saving attendance')
                    data=dict(day=day,kind='work',start=None,end=None,break_minutes=0,duration_minutes=wanted,minutes=wanted,
                        hourly_cents=rate['hourly_cents'],basis=rate['basis'],amount_cents=rounded(Decimal(wanted)*rate['hourly_cents']/60),note='')
                    record_id=str(uuid4());db.execute('INSERT INTO work_employee_records (id,employee_id,category,data,created_by,updated_by) VALUES (%s,%s,\'time\',%s,%s,%s)',
                        (record_id,identifier,Jsonb(data),self.actor(user).user_id,self.actor(user).user_id))
            for change in value.mileage_updates:
                day=change.day.isoformat()
                if day<employee['data']['start_date']:raise ConversationError(422,'Mileage date precedes employment')
                previous=[x for x in summary['allowances'] if x.get('day')==day and x['kind']=='kilometres']
                rates={x['unit_cents'] for x in previous}
                if len(rates)>1:raise ConversationError(409,'This date has mileage at different rates. Edit those expense entries individually')
                if previous and sum(Decimal(x['quantity']) for x in previous)==change.quantity:continue
                for row in previous:
                    self.audit(db,user,workspace,'calendar_replace_mileage',row['id'],row)
                    db.execute('UPDATE work_employee_records SET active=false,revision=revision+1,updated_by=%s WHERE id=%s',(self.actor(user).user_id,row['id']))
                if change.quantity:
                    unit_cents=employee['data'].get('kilometre_unit_cents',0)
                    data=dict(day=day,kind='kilometres',quantity=str(change.quantity),unit_cents=unit_cents,
                        amount_cents=rounded(change.quantity*unit_cents),note='Daily mileage',automatic_presence=change.automatic_presence)
                    db.execute('INSERT INTO work_employee_records (id,employee_id,category,data,created_by,updated_by) VALUES (%s,%s,\'allowance\',%s,%s,%s)',
                        (str(uuid4()),identifier,Jsonb(data),self.actor(user).user_id,self.actor(user).user_id))
            if value.clear_automatic_mileage:
                for row in summary['allowances']:
                    if row.get('day')==value.scope_day.isoformat() and row['kind']=='kilometres' and row.get('automatic_presence') is True:
                        self.audit(db,user,workspace,'remove_presence_mileage',row['id'],row)
                        db.execute('UPDATE work_employee_records SET active=false,revision=revision+1,updated_by=%s WHERE id=%s',(self.actor(user).user_id,row['id']))
            if value.scope_day:return self.summary(db,workspace,identifier,value.month)

    def remove_record(self,user,identifier,record_id,revision):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);self.employee(db,workspace,identifier)
            row=db.execute('SELECT * FROM work_employee_records WHERE id=%s AND employee_id=%s AND active',(record_id,identifier)).fetchone()
            if not row:raise ConversationError(404,'Entry not found')
            if row['revision']!=revision:raise ConversationError(409,'Entry changed. Reload first')
            self.audit(db,user,workspace,'remove_'+row['category'],record_id,row['data'])
            db.execute('UPDATE work_employee_records SET active=false,revision=revision+1,updated_by=%s WHERE id=%s',(self.actor(user).user_id,record_id))

    def monthly(self,user,identifier,month):
        with self.sessions.connect() as db:
            workspace=self.scope(db,user);return self.summary(db,workspace,identifier,month)

    def summary(self,db,workspace,identifier,month):
        employee=self.employee(db,workspace,identifier)
        records=db.execute("SELECT * FROM work_employee_records WHERE employee_id=%s AND active AND COALESCE(data->>'month',left(data->>'day',7))=%s ORDER BY COALESCE(data->>'day',data->>'month'),id",(identifier,month)).fetchall()
        rates=db.execute('SELECT id,effective_on,hourly_cents,basis,revision FROM work_employee_rates WHERE employee_id=%s ORDER BY effective_on',(identifier,)).fetchall()
        time_records=[serialize(x) for x in records if x['category']=='time'];allowances=[serialize(x) for x in records if x['category']=='allowance']
        by_basis={basis:sum(x['amount_cents'] for x in time_records if x.get('basis')==basis) for basis in ('net','gross')}
        used={x['basis'] for x in time_records if x['kind']=='work'}
        applicable=[x for x in rates if x['effective_on'].isoformat()[:7]<=month]
        basis=next(iter(used)) if len(used)==1 else 'mixed' if used else applicable[-1]['basis'] if applicable else None
        fingerprint=hashlib.sha256(json.dumps([(str(x['id']),x['revision'],x['data']) for x in records],sort_keys=True).encode()).hexdigest()
        payment=db.execute('SELECT paid_on,fingerprint FROM work_employee_payments WHERE employee_id=%s AND month=%s',(identifier,month)).fetchone()
        return dict(employee=serialize(employee),month=month,currency='EUR',time_entries=time_records,allowances=allowances,
            rates=[dict(id=str(x['id']),effective_on=x['effective_on'].isoformat(),hourly_cents=x['hourly_cents'],basis=x['basis'],revision=x['revision']) for x in rates],
            minutes=sum(x['minutes'] for x in time_records),remuneration_cents=sum(x['amount_cents'] for x in time_records),
            allowances_cents=sum(x['amount_cents'] for x in allowances),basis=basis,remuneration_by_basis=by_basis,
            absence_days=sum(x['kind']=='absence' for x in time_records),leave_days=sum(x['kind']=='leave' for x in time_records),
            fingerprint=fingerprint,payment=None if not payment else dict(paid_on=payment['paid_on'].isoformat(),matches_current_summary=payment['fingerprint']==fingerprint))

    def payment(self,user,identifier,month,value):
        with self.sessions.connect() as db:
            workspace=self.lock(db,user);summary=self.summary(db,workspace,identifier,month)
            if summary['remuneration_cents']+summary['allowances_cents']<=0:raise ConversationError(409,'Record positive remuneration or allowances before confirming payment')
            if summary['fingerprint']!=value.fingerprint:raise ConversationError(409,'Summary changed. Reload before confirming payment')
            if summary['payment'] and summary['payment']['matches_current_summary']:raise ConversationError(409,'Payment already recorded for this summary')
            old=db.execute('SELECT snapshot FROM work_employee_payments WHERE employee_id=%s AND month=%s',(identifier,month)).fetchone()
            if old:self.audit(db,user,workspace,'replace_payment_confirmation',identifier,old['snapshot'])
            db.execute('INSERT INTO work_employee_payments VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(employee_id,month) DO UPDATE SET paid_on=EXCLUDED.paid_on,snapshot=EXCLUDED.snapshot,fingerprint=EXCLUDED.fingerprint,recorded_by=EXCLUDED.recorded_by',
                (identifier,month,value.paid_on,Jsonb(summary),value.fingerprint,self.actor(user).user_id))

