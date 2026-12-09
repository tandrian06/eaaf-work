"""Personal/shared tasks, due dates, revision conflicts and retry safety in CI PostgreSQL."""
from uuid import uuid4
from test_rentals import rental_browser,HEADERS

def value(**changes):return dict(title='Book dentist appointment',due_on=None,application=None,request_id=str(uuid4()),**changes)
def test_task_lifecycle_and_retry_preserves_completion_and_edits(rental_browser):
    c,sign_in,_=rental_browser;sign_in([])
    body=value();assert c.post('/api/tasks/items',json=body).status_code==403
    r=c.post('/api/tasks/items',headers=HEADERS,json=body);assert r.status_code==200,r.text
    row=r.json();base='/api/tasks/items/'+row['id']
    assert row['done'] is False and row['due_on'] is None
    assert c.post('/api/tasks/items',headers=HEADERS,json=body).json()['id']==row['id']
    assert len(c.get('/api/tasks').json()['tasks'])==1
    assert c.put(base+'/state',headers=HEADERS,json=dict(done=True,revision=0)).status_code==200
    assert c.post('/api/tasks/items',headers=HEADERS,json=body).json()['done'] is True
    assert c.put(base+'/state',headers=HEADERS,json=dict(done=False,revision=0)).status_code==409
    edited=dict(title='Send rent receipts',due_on='2027-01-05',application='rentals',revision=1)
    assert c.put(base,headers=HEADERS,json=edited).status_code==200
    replay=c.post('/api/tasks/items',headers=HEADERS,json=body).json();assert replay['title']=='Send rent receipts' and replay['done']
    assert c.post('/api/tasks/items',headers=HEADERS,json=dict(body,title='Changed request')).status_code==409
    assert c.put(base,headers=HEADERS,json=edited).status_code==409
    assert c.put(base+'/state',headers=HEADERS,json=dict(done=False,revision=2)).status_code==200
    assert c.delete(base+'?revision=2',headers=HEADERS).status_code==409
    assert c.delete(base+'?revision=3',headers=HEADERS).status_code==204
    assert c.get('/api/tasks').json()['tasks']==[]
    assert c.post('/api/tasks/items',headers=HEADERS,json=body).status_code==409

def test_task_dates_titles_links_and_unauthenticated_access(rental_browser):
    c,sign_in,_=rental_browser;sign_in([])
    for change in [dict(title=' '),dict(title='x'*251),dict(title='Bad\x00title'),dict(due_on='2100-01-01'),dict(application='https://untrusted.invalid')]:
        body=value();body.update(change);assert c.post('/api/tasks/items',headers=HEADERS,json=body).status_code==422
    for day in ['2000-01-01','2099-12-31',None]:
        body=value();body['due_on']=day;assert c.post('/api/tasks/items',headers=HEADERS,json=body).status_code==200
    assert c.get('/api/tasks',headers={'X-Task-Workspace':'invalid'}).status_code==422
    c.cookies.clear();assert c.get('/api/tasks').status_code==401
    assert c.get('/applications/tasks',follow_redirects=False).status_code==303

def test_task_sharing_is_independent_and_membership_checked(rental_browser):
    c,sign_in,_=rental_browser;owner=sign_in([],email='owner@example.test',verified=True)
    row=c.post('/api/tasks/items',headers=HEADERS,json=value()).json();base='/api/tasks/items/'+row['id']
    invite=c.post('/api/tasks/sharing/invitations',headers=HEADERS,json={'email':'partner@example.test'}).json()['id']
    sign_in([],email='partner@example.test',verified=False)
    assert c.post('/api/tasks/invitations/'+invite+'/accept',headers=HEADERS).status_code==403
    member=sign_in([],email='partner@example.test',verified=True)
    assert c.post('/api/tasks/invitations/'+invite+'/accept',headers=HEADERS).status_code==200
    shared={**HEADERS,'X-Task-Workspace':owner}
    assert c.get('/api/tasks').json()['tasks']==[]
    assert len(c.get('/api/tasks',headers=shared).json()['tasks'])==1
    assert c.put(base+'/state',headers=shared,json=dict(done=True,revision=0)).status_code==200
    assert c.put('/api/tasks/sharing',headers=shared,json={'name':'Forbidden'}).status_code==403
    assert c.get('/api/expenses?month=2024-01',headers={'X-Expense-Workspace':owner}).status_code==404
    import os
    from eaaf_work.sessions import PostgresSessions
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
        owner_subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(owner,)).fetchone()['subject']
        member_subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(member,)).fetchone()['subject']
    sign_in([],email='owner@example.test',verified=True,existing_subject=owner_subject)
    assert c.delete('/api/tasks/sharing/members/'+member,headers=HEADERS).status_code==204
    sign_in([],email='partner@example.test',verified=True,existing_subject=member_subject)
    assert c.get('/api/tasks',headers=shared).status_code==404
    assert c.put(base+'/state',headers=shared,json=dict(done=False,revision=1)).status_code==404


def test_linking_groceries_creates_both_atomically_and_retry_keeps_purchase(rental_browser):
    c,sign_in,_=rental_browser;sign_in(['work-marketing'])
    body=dict(value(),title='Acheter du papier toilette',application='groceries')
    result=c.post('/api/tasks/items',headers=HEADERS,json=body);assert result.status_code==200,result.text
    task=result.json();product=task['shopping'];assert product['name']=='papier toilette'
    assert len(c.get('/api/groceries').json()['items'])==1
    assert c.post('/api/tasks/items',headers=HEADERS,json=body).json()['id']==task['id']
    assert len(c.get('/api/groceries').json()['items'])==1
    assert c.put('/api/groceries/items/'+product['item_id'],headers=HEADERS,json=dict(bought=True,revision=0)).status_code==200
    edit=dict(title=task['title'],application='groceries',due_on='2027-01-05',revision=0)
    assert c.put('/api/tasks/items/'+task['id'],headers=HEADERS,json=edit).status_code==200
    assert c.get('/api/groceries').json()['items'][0]['bought'] is True
    assert c.get('/api/tasks').json()['tasks'][0]['done'] is False


def test_automatic_shopping_requires_both_app_permission_and_workspace_membership(rental_browser):
    c,sign_in,_=rental_browser;other=sign_in(['work-marketing'],email='other@example.test',verified=True)
    c.get('/api/groceries')
    sign_in([],email='owner@example.test',verified=True)
    body=dict(value(),application='groceries')
    assert c.post('/api/tasks/items',headers=HEADERS,json=body).status_code==403
    sign_in(['work-marketing'],email='owner@example.test',verified=True)
    body['shopping']=dict(workspace_id=other,name='Paper')
    assert c.post('/api/tasks/items',headers=HEADERS,json=body).status_code==404
    assert c.get('/api/tasks').json()['tasks']==[]
    assert c.get('/api/groceries').json()['items']==[]
    body['shopping']['workspace_id']=c.get('/auth/me').json()['user']['id']
    saved=c.post('/api/tasks/items',headers=HEADERS,json=body);assert saved.status_code==200,saved.text
    task=saved.json()
    bad_edit=dict(title='Changed',application='groceries',due_on=None,revision=0,shopping=dict(workspace_id=other,name='Forbidden'))
    assert c.put('/api/tasks/items/'+task['id'],headers=HEADERS,json=bad_edit).status_code==404
    assert c.get('/api/tasks').json()['tasks'][0]['title']==task['title']
    assert len(c.get('/api/groceries').json()['items'])==1


def test_product_is_rolled_back_if_task_insert_fails(rental_browser,monkeypatch):
    c,sign_in,_=rental_browser;sign_in(['work-marketing'])
    from eaaf_work.tasks import Tasks
    from eaaf_work.conversations import ConversationError
    def reject_audit(*args):raise ConversationError(409,'Synthetic late task failure')
    monkeypatch.setattr(Tasks,'audit',reject_audit)
    result=c.post('/api/tasks/items',headers=HEADERS,json=dict(value(),application='groceries'))
    assert result.status_code==409
    assert c.get('/api/tasks').json()['tasks']==[]
    assert c.get('/api/groceries').json()['items']==[]
