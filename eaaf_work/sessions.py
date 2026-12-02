"""Server-side identity state, owned by Work and independent of the IdP."""
import hashlib
import time
import uuid

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class PostgresSessions:
    def __init__(self, url):
        self.url = url

    def connect(self):
        return psycopg.connect(self.url, connect_timeout=5, row_factory=dict_row)

    def initialize(self):
        with self.connect() as db:
            # Serialize schema creation when multiple replicas start together.
            db.execute('SELECT pg_advisory_xact_lock(1161904454, 4)')
            db.execute('''
                CREATE TABLE IF NOT EXISTS work_users (
                    id UUID PRIMARY KEY, issuer TEXT NOT NULL, subject TEXT NOT NULL,
                    display_name TEXT NOT NULL, email TEXT,
                    created_at BIGINT NOT NULL, last_login_at BIGINT NOT NULL,
                    UNIQUE (issuer, subject)
                );
                CREATE TABLE IF NOT EXISTS work_sessions (
                    token_hash TEXT PRIMARY KEY, user_id UUID NOT NULL REFERENCES work_users(id),
                    profile JSONB NOT NULL, csrf_token TEXT NOT NULL, expires_at BIGINT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS work_sessions_expiry ON work_sessions(expires_at);
                CREATE TABLE IF NOT EXISTS work_login_flows (
                    state_hash TEXT PRIMARY KEY, binding_hash TEXT NOT NULL,
                    data JSONB NOT NULL, expires_at BIGINT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS work_login_flows_expiry ON work_login_flows(expires_at);
            ''')

    def check(self):
        with self.connect() as db:
            db.execute('SELECT 1 FROM work_sessions LIMIT 1')

    def save_flow(self, state, binding, data, expires_at):
        with self.connect() as db:
            now = int(time.time())
            db.execute('DELETE FROM work_login_flows WHERE expires_at <= %s', (now,))
            db.execute('DELETE FROM work_sessions WHERE expires_at <= %s', (now,))
            db.execute('INSERT INTO work_login_flows VALUES (%s,%s,%s,%s)',
                       (digest(state), digest(binding), Jsonb(data), expires_at))

    def consume_flow(self, state, binding):
        with self.connect() as db:
            row = db.execute('''DELETE FROM work_login_flows
                WHERE state_hash=%s AND binding_hash=%s AND expires_at>%s RETURNING data''',
                (digest(state), digest(binding), int(time.time()))).fetchone()
            return row['data'] if row else None

    def create_session(self, token, profile, csrf_token, expires_at, previous=None):
        now = int(time.time())
        with self.connect() as db:
            row = db.execute('''INSERT INTO work_users
                (id,issuer,subject,display_name,email,created_at,last_login_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (issuer,subject) DO UPDATE SET
                    display_name=EXCLUDED.display_name,email=EXCLUDED.email,last_login_at=EXCLUDED.last_login_at
                RETURNING id''', (str(uuid.uuid4()), profile['issuer'], profile['subject'],
                                  profile['display_name'], profile.get('email'), now, now)).fetchone()
            stored = dict(profile, id=str(row['id']))
            if previous:
                db.execute('DELETE FROM work_sessions WHERE token_hash=%s', (digest(previous),))
            db.execute('INSERT INTO work_sessions VALUES (%s,%s,%s,%s,%s)',
                       (digest(token), row['id'], Jsonb(stored), csrf_token, expires_at))
            return stored

    def get_session(self, token):
        with self.connect() as db:
            row = db.execute('SELECT profile,csrf_token,expires_at FROM work_sessions WHERE token_hash=%s AND expires_at>%s',
                             (digest(token), int(time.time()))).fetchone()
            return dict(row) if row else None

    def delete_session(self, token):
        with self.connect() as db:
            db.execute('DELETE FROM work_sessions WHERE token_hash=%s', (digest(token),))
