"""Private conversation history, scoped by stable user ID and department."""
import time
import uuid

from psycopg.types.json import Jsonb


class ConversationError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class Conversations:
    def __init__(self, sessions):
        self.sessions = sessions

    def initialize(self):
        with self.sessions.connect() as db:
            db.execute('SELECT pg_advisory_xact_lock(1161904454, 5)')
            db.execute('''
                CREATE TABLE IF NOT EXISTS work_conversations (
                    id UUID PRIMARY KEY, user_id UUID NOT NULL REFERENCES work_users(id),
                    department TEXT NOT NULL, title TEXT NOT NULL, model TEXT NOT NULL,
                    use_knowledge BOOLEAN NOT NULL, retrieval TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0,
                    pending_request UUID, pending_until BIGINT,
                    created_at BIGINT NOT NULL, updated_at BIGINT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS work_conversations_owner
                    ON work_conversations(user_id,department,updated_at DESC,id DESC);
                CREATE TABLE IF NOT EXISTS work_turns (
                    conversation_id UUID NOT NULL REFERENCES work_conversations(id) ON DELETE CASCADE,
                    request_id UUID NOT NULL, sequence INTEGER NOT NULL,
                    user_content TEXT NOT NULL, assistant_content TEXT NOT NULL,
                    sources JSONB NOT NULL, created_at BIGINT NOT NULL,
                    PRIMARY KEY (conversation_id,request_id), UNIQUE (conversation_id,sequence)
                );
            ''')

    @staticmethod
    def summary(row):
        return {key: str(row[key]) if key == 'id' else row[key] for key in (
            'id', 'department', 'title', 'model', 'use_knowledge', 'retrieval', 'revision', 'created_at', 'updated_at')}

    def create(self, user, space, model, knowledge, retrieval):
        now = int(time.time() * 1000)
        with self.sessions.connect() as db:
            row = db.execute('''INSERT INTO work_conversations
                (id,user_id,department,title,model,use_knowledge,retrieval,created_at,updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *''',
                (str(uuid.uuid4()), user, space, 'New conversation', model, knowledge, retrieval, now, now)).fetchone()
            return self.summary(row)

    def list(self, user, space, before=None):
        with self.sessions.connect() as db:
            rows = db.execute('''SELECT * FROM work_conversations WHERE user_id=%s AND department=%s
                AND (%s::bigint IS NULL OR (updated_at,id)<(%s,%s::uuid))
                ORDER BY updated_at DESC,id DESC LIMIT 51''',
                (user, space, before[0] if before else None, before[0] if before else None,
                 before[1] if before else None)).fetchall()
            items = [self.summary(row) for row in rows[:50]]
            cursor = f"{rows[49]['updated_at']}:{rows[49]['id']}" if len(rows) > 50 else None
            return {'conversations': items, 'next_cursor': cursor}

    @staticmethod
    def owned(db, user, space, conversation, lock=False):
        row = db.execute('''SELECT * FROM work_conversations
            WHERE id=%s AND user_id=%s AND department=%s''' + (' FOR UPDATE' if lock else ''),
            (conversation, user, space)).fetchone()
        if not row:
            raise ConversationError(404, 'Conversation not found')
        return row

    def get(self, user, space, conversation):
        with self.sessions.connect() as db:
            # Keep metadata and its messages consistent with a concurrent committed turn.
            row = self.owned(db, user, space, conversation, lock=True)
            turns = db.execute('SELECT * FROM work_turns WHERE conversation_id=%s ORDER BY sequence',
                               (conversation,)).fetchall()
            messages = []
            for turn in turns:
                messages.extend([{'role': 'user', 'content': turn['user_content']},
                                 {'role': 'assistant', 'content': turn['assistant_content'], 'sources': turn['sources']}])
            return dict(self.summary(row), messages=messages,
                        generating=bool(row['pending_request'] and row['pending_until'] > time.time()))

    @staticmethod
    def answer(conversation, turn):
        return {'conversation_id': str(conversation), 'revision': turn['sequence'],
                'message': {'role': 'assistant', 'content': turn['assistant_content']}, 'sources': turn['sources']}

    def begin(self, user, space, conversation, request_id, revision, content):
        with self.sessions.connect() as db:
            row = self.owned(db, user, space, conversation, lock=True)
            previous = db.execute('SELECT * FROM work_turns WHERE conversation_id=%s AND request_id=%s',
                                  (conversation, request_id)).fetchone()
            if previous:
                if previous['user_content'] != content:
                    raise ConversationError(409, 'This request identifier has already been used')
                return {'cached': self.answer(conversation, previous)}
            if row['pending_request'] and row['pending_until'] > time.time():
                raise ConversationError(409, 'A reply is still being generated. Reopen this conversation shortly.')
            if row['revision'] != revision:
                raise ConversationError(409, 'This conversation has changed. Reopen it before sending another message.')
            turns = db.execute('SELECT user_content,assistant_content FROM work_turns WHERE conversation_id=%s ORDER BY sequence',
                               (conversation,)).fetchall()
            messages = []
            for turn in turns:
                messages.extend([{'role': 'user', 'content': turn['user_content']},
                                 {'role': 'assistant', 'content': turn['assistant_content']}])
            if len(turns) >= 100 or sum(len(message['content']) for message in messages) + len(content) > 200000:
                raise ConversationError(409, 'This conversation is full. Start a new chat.')
            db.execute('UPDATE work_conversations SET pending_request=%s,pending_until=%s WHERE id=%s',
                       (request_id, int(time.time()) + 300, conversation))
            return {'conversation': self.summary(row), 'messages': messages + [{'role': 'user', 'content': content}]}

    def finish(self, user, space, conversation, request_id, content, reply, sources):
        with self.sessions.connect() as db:
            row = self.owned(db, user, space, conversation, lock=True)
            if str(row['pending_request']) != str(request_id):
                raise ConversationError(409, 'The reply could not be saved. Reopen the conversation.')
            now = int(time.time() * 1000)
            turn = db.execute('''INSERT INTO work_turns VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *''',
                (conversation, request_id, row['revision'] + 1, content, reply, Jsonb(sources), now)).fetchone()
            title = ' '.join(content.split())[:80] if row['revision'] == 0 else row['title']
            db.execute('''UPDATE work_conversations SET revision=revision+1,title=%s,updated_at=%s,
                pending_request=NULL,pending_until=NULL WHERE id=%s''', (title, now, conversation))
            return self.answer(conversation, turn)

    def abort(self, user, space, conversation, request_id):
        with self.sessions.connect() as db:
            db.execute('''UPDATE work_conversations SET pending_request=NULL,pending_until=NULL
                WHERE id=%s AND user_id=%s AND department=%s AND pending_request=%s''',
                (conversation, user, space, request_id))
