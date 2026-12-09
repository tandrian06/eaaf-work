"""Home read model: periods, real recorded amounts, memberships, permissions and no writes."""
from datetime import date
from uuid import uuid4
import os
import pytest
from test_rentals import rental_browser,HEADERS,setup_rental
from test_tasks import value
from test_expenses import value as expense_value
from test_employees import EMPLOYEE,RATE,SHIFT
from eaaf_work.sessions import PostgresSessions

@pytest.fixture
def fixed_dashboard(monkeypatch,rental_browser):
    monkeypatch.setattr('eaaf_work.dashboard.today',lambda:date(2024,1,10))
    return rental_browser

def add_task(c,title,day=None):
    response=c.post('/api/tasks/items',headers=HEADERS,json=dict(value(),title=title,due_on=day));assert response.status_code==200,response.text
    return response.json()

def test_dashboard_periods_counts_bounded_lists_and_year_boundary(fixed_dashboard,monkeypatch):
    c,sign_in,_=fixed_dashboard;sign_in([])
    add_task(c,'Overdue','2024-01-09');today=add_task(c,'Today','2024-01-10');add_task(c,'This week','2024-01-13');add_task(c,'Next week','2024-01-15');add_task(c,'Undated')
    result=c.get('/api/dashboard');assert result.status_code==200,result.text
    data=result.json();assert data['tasks']['counts']==dict(open=5,today=1,week=3,overdue=1,undated=1)
    assert {x['title'] for x in data['tasks']['items']}=={'Overdue','Today'}
    assert data['week_start']=='2024-01-08' and data['week_end']=='2024-01-14'
    week=c.get('/api/dashboard?period=week').json();assert {x['title'] for x in week['tasks']['items']}=={'Overdue','Today','This week'}
    assert c.put('/api/tasks/items/'+today['id']+'/state',headers=HEADERS,json=dict(done=True,revision=0)).status_code==200
    assert c.get('/api/dashboard').json()['tasks']['counts']['today']==0
    for i in range(10):add_task(c,'Extra '+str(i),'2024-01-10')
    bounded=c.get('/api/dashboard').json()['tasks'];assert len(bounded['items'])==8 and bounded['counts']['today']==10
    monkeypatch.setattr('eaaf_work.dashboard.today',lambda:date(2024,12,31))
    add_task(c,'Next year this week','2025-01-04');add_task(c,'Later next year','2025-01-06')
    boundary=c.get('/api/dashboard?period=week').json();assert boundary['week_start']=='2024-12-30' and boundary['week_end']=='2025-01-05'
    assert 'Next year this week' in {x['title'] for x in boundary['tasks']['items']}
    assert 'Later next year' not in {x['title'] for x in boundary['tasks']['items']}
    assert c.get('/api/dashboard?period=month').status_code==422

def test_dashboard_recorded_app_previews_and_department_permissions(fixed_dashboard):
    c,sign_in,_=fixed_dashboard;owner=sign_in(['work-admin'])
    c.post('/api/groceries/items',headers=HEADERS,json=dict(name='Paper',request_id=str(uuid4())))
    c.post('/api/expenses/records',headers=HEADERS,json=dict(expense_value(),day='2024-01-09',amount_cents=1234))
    property_id=setup_rental(c)
    paid=c.post('/api/rentals/properties/'+property_id+'/income',headers=HEADERS,json=dict(month='2024-01',paid_on='2024-01-09',payment_confirmed=True,rent_cents=99500,charges_cents=8500));assert paid.status_code==200,paid.text
    employee=c.post('/api/employees/records',headers=HEADERS,json=EMPLOYEE).json()['id']
    assert c.post('/api/employees/records/'+employee+'/rates',headers=HEADERS,json=RATE).status_code==204
    assert c.post('/api/employees/records/'+employee+'/time',headers=HEADERS,json=SHIFT).status_code==200
    data=c.get('/api/dashboard').json()['apps']
    assert data['groceries']['pending']==1 and data['expenses']['amount_cents']==1234
    assert data['rentals']['properties']==1 and data['rentals']['without_receipt']==1
    assert data['employees']['employees']==1 and data['employees']['minutes']==180
    assert all(x['spaces'][0]['id']==owner for x in data.values())
    sign_in(['work-admin'])
    assert c.get('/api/dashboard').json()['apps']['expenses']['amount_cents']==0
    sign_in([])
    limited=c.get('/api/dashboard').json();assert set(limited['apps'])=={'expenses'}
    assert limited['apps']['expenses']['amount_cents']==0

def test_dashboard_all_shared_spaces_count_once_and_revocation(fixed_dashboard):
    c,sign_in,_=fixed_dashboard;owner=sign_in([],email='owner@example.test',verified=True)
    add_task(c,'Personal','2024-01-10')
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(owner,)).fetchone()['subject']
    partner=sign_in([],email='partner@example.test',verified=True)
    add_task(c,'Shared','2024-01-10')
    invite=c.post('/api/tasks/sharing/invitations',headers=HEADERS,json={'email':'owner@example.test'}).json()['id']
    c.put('/api/tasks/sharing',headers=HEADERS,json={'name':'Household tasks'})
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:partner_subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(partner,)).fetchone()['subject']
    sign_in([],email='owner@example.test',verified=True,existing_subject=subject)
    c.post('/api/tasks/invitations/'+invite+'/accept',headers=HEADERS)
    all_data=c.get('/api/dashboard').json()['tasks'];assert all_data['counts']['today']==2
    assert {x['workspace_id'] for x in all_data['items']}=={owner,partner}
    assert 'Household tasks' in {x['workspace_name'] for x in all_data['items']}
    only=c.get('/api/dashboard?task_workspace='+partner).json()['tasks'];assert only['counts']['today']==1 and only['items'][0]['title']=='Shared'
    assert c.get('/api/dashboard?task_workspace='+str(uuid4())).status_code==404
    sign_in([],email='partner@example.test',verified=True,existing_subject=partner_subject)
    c.delete('/api/tasks/sharing/members/'+owner,headers=HEADERS)
    sign_in([],email='owner@example.test',verified=True,existing_subject=subject)
    assert c.get('/api/dashboard').json()['tasks']['counts']['today']==1
    assert c.get('/api/dashboard?task_workspace='+partner).status_code==404

def test_dashboard_does_not_create_business_workspaces_or_records(fixed_dashboard):
    c,sign_in,_=fixed_dashboard;owner=sign_in([])
    def counts():
        with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
            return [db.execute('SELECT count(*) AS n FROM '+table+' WHERE '+column+'=%s',(owner,)).fetchone()['n'] for table,column in [('work_task_workspaces','id'),('work_expense_workspaces','id'),('work_grocery_workspaces','id'),('work_tasks','workspace_id'),('work_expenses','workspace_id')]]
    before=counts();result=c.get('/api/dashboard');assert result.status_code==200,result.text
    assert counts()==before and result.headers['cache-control']=='no-store'
    c.cookies.clear();assert c.get('/api/dashboard').status_code==401
