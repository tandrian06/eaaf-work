"""Independent shared workspace membership for new Work applications."""
import time
from dataclasses import dataclass
from uuid import uuid4
from .conversations import ConversationError

@dataclass(frozen=True)
class WorkspaceActor:
    user_id:str
    workspace_id:str|None=None

class SharedWorkspaces:
    def __init__(self,sessions,kind='grocery'):
        if kind not in ('grocery','task'):raise ValueError('Unsupported workspace namespace')
        self.sessions=sessions;self.kind=kind
    def initialize(self):
        with self.sessions.connect() as db:
            db.execute('SELECT pg_advisory_xact_lock(1161904454,11)')
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS work_{self.kind}_workspaces(id UUID PRIMARY KEY REFERENCES work_users(id) ON DELETE CASCADE,name TEXT NOT NULL,created_at BIGINT NOT NULL);
                CREATE TABLE IF NOT EXISTS work_{self.kind}_members(workspace_id UUID NOT NULL REFERENCES work_{self.kind}_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,user_id UUID NOT NULL REFERENCES work_users(id) ON DELETE CASCADE,joined_at BIGINT NOT NULL,PRIMARY KEY(workspace_id,user_id));
                CREATE INDEX IF NOT EXISTS work_{self.kind}_members_user ON work_{self.kind}_members(user_id);
                CREATE TABLE IF NOT EXISTS work_{self.kind}_invites(id UUID PRIMARY KEY,workspace_id UUID NOT NULL REFERENCES work_{self.kind}_workspaces(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,email TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('pending','accepted','revoked')),created_at BIGINT NOT NULL,expires_at BIGINT NOT NULL,UNIQUE(workspace_id,email));
            """)
    @staticmethod
    def actor(user):
        return user if isinstance(user, WorkspaceActor) else WorkspaceActor(str(user))

    def scope(self, db, user, manage=False, write=False):
        actor = self.actor(user)
        # New OIDC users also get a personal workspace without waiting for a restart.
        db.execute(f'INSERT INTO work_{self.kind}_workspaces VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',
                   (actor.user_id, 'My tasks' if self.kind=='task' else 'My groceries', int(time.time())))
        db.execute(f'INSERT INTO work_{self.kind}_members VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',
                   (actor.user_id, actor.user_id, int(time.time())))
        selected = actor.workspace_id or actor.user_id
        row = db.execute(f'''SELECT w.id,w.name FROM work_{self.kind}_workspaces w JOIN work_{self.kind}_members m ON m.workspace_id=w.id
            WHERE w.id=%s AND m.user_id=%s FOR ''' + ('UPDATE' if manage or write else 'SHARE') + ' OF w',
            (selected, actor.user_id)).fetchone()
        if not row:
            raise ConversationError(404, 'Workspace not found or access has been removed')
        if manage and str(row['id']) != str(actor.user_id):
            raise ConversationError(403, 'Only the workspace owner can manage sharing')
        return str(row['id'])

    def workspaces(self, user, email=None):
        actor = self.actor(user)
        with self.sessions.connect() as db:
            self.scope(db, WorkspaceActor(actor.user_id))
            rows = db.execute(f'''SELECT w.id,w.name,w.created_at FROM work_{self.kind}_workspaces w
                JOIN work_{self.kind}_members m ON m.workspace_id=w.id WHERE m.user_id=%s ORDER BY w.created_at,w.id''',
                (actor.user_id,)).fetchall()
            invites = db.execute(f'''SELECT i.id,w.name,i.expires_at FROM work_{self.kind}_invites i JOIN work_{self.kind}_workspaces w ON w.id=i.workspace_id
                WHERE i.email=%s AND i.status='pending' AND i.expires_at>%s ORDER BY i.created_at''',
                (email, int(time.time()))).fetchall() if email else []
            return dict(workspaces=[dict(id=str(row['id']),name=row['name'],role='owner' if str(row['id'])==actor.user_id else 'member') for row in rows],
                        invitations=[dict(id=str(row['id']),name=row['name'],expires_at=row['expires_at']) for row in invites])

    def sharing(self, user):
        actor = self.actor(user)
        with self.sessions.connect() as db:
            workspace = self.scope(db, actor)
            name = db.execute(f'SELECT name FROM work_{self.kind}_workspaces WHERE id=%s', (workspace,)).fetchone()['name']
            members = db.execute(f'''SELECT u.id,u.display_name FROM work_{self.kind}_members m JOIN work_users u ON u.id=m.user_id
                WHERE m.workspace_id=%s ORDER BY m.joined_at,u.id''', (workspace,)).fetchall()
            owner = workspace == actor.user_id
            invitations = db.execute(f'''SELECT id,email,expires_at FROM work_{self.kind}_invites
                WHERE workspace_id=%s AND status='pending' AND expires_at>%s ORDER BY created_at''',
                (workspace, int(time.time()))).fetchall() if owner else []
            return dict(id=workspace,name=name,role='owner' if owner else 'member',
                        members=[dict(id=str(row['id']),name=row['display_name'],role='owner' if str(row['id'])==workspace else 'member') for row in members],
                        invitations=[dict(id=str(row['id']),email=row['email'],expires_at=row['expires_at']) for row in invitations])

    def rename(self, user, name):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            db.execute(f'UPDATE work_{self.kind}_workspaces SET name=%s WHERE id=%s', (name, workspace))

    def invite(self, user, email):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            present = db.execute(f'''SELECT 1 FROM work_{self.kind}_members m JOIN work_users u ON u.id=m.user_id
                WHERE m.workspace_id=%s AND lower(u.email)=%s''', (workspace,email)).fetchone()
            if present:
                raise ConversationError(409, 'This person is already a member')
            count = db.execute(f'SELECT count(*) AS n FROM work_{self.kind}_members WHERE workspace_id=%s', (workspace,)).fetchone()['n']
            pending = db.execute(f"SELECT count(*) AS n FROM work_{self.kind}_invites WHERE workspace_id=%s AND status='pending' AND expires_at>%s", (workspace,int(time.time()))).fetchone()['n']
            if count+pending >= 25:
                raise ConversationError(409, 'This workspace supports up to 25 members and pending invitations')
            identifier = str(uuid4())
            db.execute(f'''INSERT INTO work_{self.kind}_invites VALUES (%s,%s,%s,'pending',%s,%s)
                ON CONFLICT(workspace_id,email) DO UPDATE SET id=EXCLUDED.id,status='pending',created_at=EXCLUDED.created_at,expires_at=EXCLUDED.expires_at''',
                (identifier,workspace,email,int(time.time()),int(time.time())+7*86400))
            return dict(id=identifier)

    def accept(self, user, identifier, verified_email):
        if not verified_email:
            raise ConversationError(403, 'Sign out and sign in with a verified email address to accept invitations')
        actor = self.actor(user)
        with self.sessions.connect() as db:
            row = db.execute(f'''SELECT w.id FROM work_{self.kind}_workspaces w JOIN work_{self.kind}_invites i ON i.workspace_id=w.id
                WHERE i.id=%s AND i.email=%s AND i.status='pending' AND i.expires_at>%s FOR UPDATE OF w''',
                (identifier,verified_email,int(time.time()))).fetchone()
            if not row:
                raise ConversationError(404, 'Invitation not found, expired or no longer available')
            workspace = str(row['id'])
            # Recheck under the workspace lock so cancel/remove and accept are serialized.
            valid = db.execute(f"SELECT 1 FROM work_{self.kind}_invites WHERE id=%s AND email=%s AND status='pending' AND expires_at>%s",
                               (identifier,verified_email,int(time.time()))).fetchone()
            if not valid:
                raise ConversationError(404, 'Invitation is no longer available')
            db.execute(f'INSERT INTO work_{self.kind}_members VALUES (%s,%s,%s) ON CONFLICT DO NOTHING', (workspace,actor.user_id,int(time.time())))
            db.execute(f"UPDATE work_{self.kind}_invites SET status='accepted' WHERE id=%s", (identifier,))
            return dict(workspace_id=workspace)

    def remove_member(self, user, member):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            if str(member)==workspace:
                raise ConversationError(409, 'The owner cannot be removed')
            db.execute(f'DELETE FROM work_{self.kind}_members WHERE workspace_id=%s AND user_id=%s', (workspace,member))

    def cancel_invite(self, user, identifier):
        with self.sessions.connect() as db:
            workspace = self.scope(db, user, manage=True)
            result = db.execute(f"UPDATE work_{self.kind}_invites SET status='revoked' WHERE id=%s AND workspace_id=%s AND status='pending'", (identifier,workspace))
            if not result.rowcount:
                raise ConversationError(404, 'Pending invitation not found')

    def lock(self,db,user):
        return self.scope(db,user,write=True)


