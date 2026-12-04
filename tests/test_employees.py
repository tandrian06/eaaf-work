"""PostgreSQL integration: monetary history, corrections and independent sharing."""
from test_rentals import rental_browser,HEADERS

EMPLOYEE=dict(first_name='Camille',last_name='Exemple',address='Adresse fictive',job_type='Childcare',start_date='2024-01-01')
RATE=dict(effective_on='2024-01-01',hourly_cents=1250,basis='net')
SHIFT=dict(day='2024-01-03',kind='work',start='09:00',end='12:30',break_minutes=30,note='Morning')

def setup(client,sign_in):
    user=sign_in(['work-hr'],email='owner@example.test',verified=True)
    result=client.post('/api/employees/records',headers=HEADERS,json=EMPLOYEE)
    assert result.status_code==200,result.text
    base='/api/employees/records/'+result.json()['id']
    assert client.post(base+'/rates',headers=HEADERS,json=RATE).status_code==204
    return user,base

def test_employee_time_rates_allowances_and_changed_payment(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    assert c.post(base+'/time',json=SHIFT).status_code==403
    assert c.post(base+'/time',headers=HEADERS,json=dict(SHIFT,end='08:00')).status_code==422
    created=c.post(base+'/time',headers=HEADERS,json=SHIFT);assert created.status_code==200,created.text
    entry=created.json()['id']
    assert c.post(base+'/time',headers=HEADERS,json=SHIFT).status_code==409
    assert c.post(base+'/time',headers=HEADERS,json=dict(day=SHIFT['day'],kind='absence')).status_code==409
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(day=SHIFT['day'],kind='kilometres',quantity='12.50',unit_cents=40,note='Journey')).status_code==200
    summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['minutes']==180 and summary['remuneration_cents']==3750 and summary['allowances_cents']==500
    paid=dict(paid_on='2024-02-01',fingerprint=summary['fingerprint'])
    assert c.post(base+'/payment?month=2024-01',headers=HEADERS,json=paid).status_code==204
    assert c.post(base+'/payment?month=2024-01',headers=HEADERS,json=paid).status_code==409
    assert c.post(base+'/rates',headers=HEADERS,json=dict(RATE,effective_on='2024-01-02')).status_code==409
    assert c.post(base+'/rates',headers=HEADERS,json=dict(RATE,effective_on='2024-02-01',hourly_cents=1400)).status_code==204
    assert c.get(base+'/summary?month=2024-01').json()['remuneration_cents']==3750
    assert c.put(base+'/time/'+entry,headers=HEADERS,json=dict(SHIFT,end='13:00',revision=0)).status_code==200
    assert c.put(base+'/time/'+entry,headers=HEADERS,json=dict(SHIFT,revision=0)).status_code==409
    summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['remuneration_cents']==4375 and not summary['payment']['matches_current_summary']
    assert c.post(base+'/payment?month=2024-01',headers=HEADERS,json=paid).status_code==409
    assert c.post(base+'/time',headers=HEADERS,json=dict(day='2024-01-04',kind='leave')).status_code==200
    assert c.get(base+'/summary?month=2024-01').json()['leave_days']==1
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(day=SHIFT['day'],kind='fixed',quantity=2,unit_cents=40,note='Invalid')).status_code==422
    assert c.post(base+'/rates',headers=HEADERS,json=dict(RATE,effective_on='2024-03-01',basis='gross')).status_code==409

def test_employee_workspace_membership_and_other_app_access_are_independent(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    invite=c.post('/api/employees/sharing/invitations',headers=HEADERS,json=dict(email='partner@example.test')).json()['id']
    member=sign_in(['work-hr'],email='partner@example.test',verified=False)
    assert c.post('/api/employees/invitations/'+invite+'/accept',headers=HEADERS).status_code==403
    sign_in(['work-hr'],email='partner@example.test',verified=True)
    accepted=c.post('/api/employees/invitations/'+invite+'/accept',headers=HEADERS)
    assert accepted.status_code==200
    member_id=c.get('/auth/me').json()['user']['id']
    shared={**HEADERS,'X-Employee-Workspace':owner}
    assert c.get(base+'/summary?month=2024-01').status_code==404
    assert c.get(base+'/summary?month=2024-01',headers=shared).status_code==200
    assert c.post(base+'/time',headers=shared,json=SHIFT).status_code==200
    assert c.post('/api/employees/sharing/invitations',headers=shared,json=dict(email='other@example.test')).status_code==403
    assert c.get('/api/rentals',headers={'X-Rental-Workspace':owner}).status_code==403
    sign_in(['work-hr'],email='outsider@example.test',verified=True)
    assert c.get(base+'/summary?month=2024-01',headers=shared).status_code==404
    assert c.get('/api/employees',headers={'X-Employee-Workspace':'invalid'}).status_code==422
    sign_in(['work-it'])
    assert c.get('/api/employees').status_code==403
    c.cookies.clear();assert c.get('/api/employees').status_code==401

def test_employee_record_mutation_is_scoped_and_archive_keeps_history(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    assert c.post(base+'/time',headers=HEADERS,json=SHIFT).status_code==200
    assert c.put(base,headers=HEADERS,json=dict(EMPLOYEE,first_name='Corrected',revision=0)).status_code==200
    assert c.put(base,headers=HEADERS,json=dict(EMPLOYEE,revision=0)).status_code==409
    assert c.delete(base+'?revision=1',headers=HEADERS).status_code==204
    summary=c.get(base+'/summary?month=2024-01').json()
    assert not summary['employee']['active'] and summary['remuneration_cents']==3750
    assert c.post(base+'/time',headers=HEADERS,json=dict(SHIFT,day='2024-01-05')).status_code==404
    sign_in(['work-hr'])
    assert c.put(base,headers=HEADERS,json=dict(EMPLOYEE,revision=2)).status_code==404
    assert c.get(base+'/summary?month=2024-01').status_code==404

def test_employee_rounding_and_future_or_missing_rates_are_explicit(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    minute=dict(SHIFT,end='09:01',break_minutes=0)
    assert c.post(base+'/time',headers=HEADERS,json=minute).status_code==200
    assert c.get(base+'/summary?month=2024-01').json()['remuneration_cents']==21
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(day=SHIFT['day'],kind='kilometres',quantity='0.25',unit_cents=42,note='Rounding')).status_code==200
    assert c.get(base+'/summary?month=2024-01').json()['allowances_cents']==11
    assert c.post(base+'/time',headers=HEADERS,json=dict(SHIFT,day='2099-01-01')).status_code==422
    assert c.post(base+'/rates',headers=HEADERS,json=dict(RATE,effective_on='2024-02-01',hourly_cents=True)).status_code==422
    second=c.post('/api/employees/records',headers=HEADERS,json=dict(EMPLOYEE,first_name='Other')).json()['id']
    assert c.post('/api/employees/records/'+second+'/time',headers=HEADERS,json=SHIFT).status_code==422
