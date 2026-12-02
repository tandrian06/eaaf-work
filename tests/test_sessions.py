"""Run against an isolated PostgreSQL service, never a deployment database."""
import os
import time

import pytest
import psycopg

from eaaf_work.sessions import PostgresSessions, digest


@pytest.mark.skipif(not os.getenv('TEST_WORK_DATABASE_URL'), reason='Requires the isolated test PostgreSQL service')
def test_shared_sessions_one_use_flows_rotation_and_expiry():
    first = PostgresSessions(os.environ['TEST_WORK_DATABASE_URL'])
    second = PostgresSessions(os.environ['TEST_WORK_DATABASE_URL'])
    first.initialize()
    with first.connect() as db:
        db.execute('TRUNCATE work_login_flows, work_sessions, work_users CASCADE')
    now = int(time.time())
    first.save_flow('state', 'binding', {'nonce': 'nonce'}, now + 60)
    assert second.consume_flow('state', 'wrong') is None
    assert second.consume_flow('state', 'binding') == {'nonce': 'nonce'}
    assert first.consume_flow('state', 'binding') is None
    profile = dict(issuer='https://issuer.test', subject='one', display_name='User', groups=[], is_admin=False)
    user = first.create_session('token-1', profile, 'csrf', now + 60)
    assert second.get_session('token-1')['profile']['id'] == user['id']
    with first.connect() as db:
        assert db.execute('SELECT token_hash FROM work_sessions').fetchone()['token_hash'] == digest('token-1')
    again = second.create_session('token-2', profile, 'csrf-2', now + 60, previous='token-1')
    assert again['id'] == user['id']
    assert first.get_session('token-1') is None
    second.delete_session('token-2')
    assert first.get_session('token-2') is None
    first.create_session('expired', profile, 'csrf', now - 1)
    assert second.get_session('expired') is None
