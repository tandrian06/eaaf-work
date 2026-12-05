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
    assert c.post(base+'/rates',headers=HEADERS,json=dict(RATE,effective_on='2024-03-01',basis='gross')).status_code==204
    assert c.get(base+'/summary?month=2024-01').json()['basis']=='net'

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

def test_calendar_presence_default_hours_specific_day_and_payments(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    assert c.put(base+'/schedule',headers=HEADERS,json=dict(default_daily_minutes=450,revision=0)).status_code==204
    assert c.put(base+'/schedule',headers=HEADERS,json=dict(default_daily_minutes=480,revision=0)).status_code==409
    # Identity edits made by an older client must not reset saved usual daily hours.
    assert c.put(base,headers=HEADERS,json=dict(EMPLOYEE,revision=1)).status_code==200
    summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['employee']['default_daily_minutes']==450
    body=dict(month='2024-01',fingerprint=summary['fingerprint'],days=[dict(day='2024-01-02',minutes=450),dict(day='2024-01-03',minutes=360)])
    assert c.put(base+'/calendar',json=body).status_code==403
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['minutes']==810 and summary['remuneration_cents']==16875
    assert len(summary['time_entries'])==2
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==409
    ids=[x['id'] for x in summary['time_entries']]
    body['fingerprint']=summary['fingerprint']
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    assert [x['id'] for x in c.get(base+'/summary?month=2024-01').json()['time_entries']]==ids
    assert c.post(base+'/payment?month=2024-01',headers=HEADERS,json=dict(paid_on='2024-02-01',fingerprint=summary['fingerprint'])).status_code==204
    body['days']=[dict(day='2024-01-02',minutes=480)]
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['minutes']==480 and not summary['payment']['matches_current_summary']
    assert c.post(base+'/time',headers=HEADERS,json=dict(SHIFT,day='2024-01-02')).status_code==409

def test_calendar_preserves_non_work_entries_and_rejects_invalid_or_foreign_changes(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    assert c.post(base+'/time',headers=HEADERS,json=dict(day='2024-01-05',kind='absence')).status_code==200
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(day='2024-01-06',kind='expense',quantity=1,unit_cents=500,note='Expense')).status_code==200
    summary=c.get(base+'/summary?month=2024-01').json()
    body=dict(month='2024-01',fingerprint=summary['fingerprint'],days=[dict(day='2024-01-03',minutes=480),dict(day='2024-01-05',minutes=480)])
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==409
    assert c.get(base+'/summary?month=2024-01').json()['minutes']==0
    for days in [[dict(day='2024-02-01',minutes=480)],[dict(day='2024-01-03',minutes=0)],[dict(day='2024-01-03',minutes=480)]*2]:
        assert c.put(base+'/calendar',headers=HEADERS,json=dict(body,days=days)).status_code==422
    body['days']=[dict(day='2024-01-03',minutes=480)]
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['absence_days']==1 and summary['allowances_cents']==500
    sign_in(['work-hr'])
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==404
    assert c.put(base+'/schedule',headers=HEADERS,json=dict(default_daily_minutes=480,revision=0)).status_code==404

def test_monthly_expenses_are_not_assigned_a_fake_day_and_can_move_months(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    body=dict(month='2024-01',kind='expense',quantity=1,unit_cents=5000,note='Monthly transport')
    result=c.post(base+'/allowances',headers=HEADERS,json=body);assert result.status_code==200,result.text
    identifier=result.json()['id'];summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['allowances_cents']==5000 and summary['allowances'][0]['month']=='2024-01'
    assert 'day' not in summary['allowances'][0]
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(body,day='2024-01-03')).status_code==422
    assert c.post(base+'/allowances',headers=HEADERS,json={key:value for key,value in body.items() if key!='month'}).status_code==422
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(body,month='2023-12')).status_code==422
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(body,month='2099-12')).status_code==422
    assert c.put(base+'/allowances/'+identifier,headers=HEADERS,json=dict(body,month='2024-02',revision=0)).status_code==200
    assert c.get(base+'/summary?month=2024-01').json()['allowances_cents']==0
    assert c.get(base+'/summary?month=2024-02').json()['allowances_cents']==5000
    assert c.put(base+'/allowances/'+identifier,headers=HEADERS,json=dict(body,revision=0)).status_code==409
    assert c.put(base+'/allowances/'+identifier,headers=HEADERS,json=dict(day='2024-02-05',kind='fixed',quantity=1,unit_cents=3500,note='Dated expense',revision=1)).status_code==200
    assert c.get(base+'/summary?month=2024-02').json()['allowances'][0]['day']=='2024-02-05'

def test_rate_basis_can_be_corrected_without_relabeling_saved_attendance(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    assert c.post(base+'/time',headers=HEADERS,json=SHIFT).status_code==200
    before=c.get(base+'/summary?month=2024-01').json();rate=before['rates'][0]
    correction=dict(hourly_cents=1400,basis='gross',revision=rate['revision'])
    url=base+'/rates/'+rate['id']
    assert c.put(url,json=correction).status_code==403
    assert c.put(url,headers=HEADERS,json=correction).status_code==204
    after=c.get(base+'/summary?month=2024-01').json()
    assert after['rates'][0]['basis']=='gross' and after['rates'][0]['hourly_cents']==1400
    assert after['time_entries']==before['time_entries'] and after['fingerprint']==before['fingerprint']
    assert after['basis']=='net' and after['remuneration_cents']==3750
    assert c.put(url,headers=HEADERS,json=correction).status_code==409
    assert c.post(base+'/time',headers=HEADERS,json=dict(SHIFT,day='2024-01-04')).status_code==200
    mixed=c.get(base+'/summary?month=2024-01').json()
    assert mixed['basis']=='mixed' and mixed['remuneration_by_basis']==dict(net=3750,gross=4200)
    sign_in(['work-hr'])
    assert c.put(url,headers=HEADERS,json=dict(correction,revision=1)).status_code==404

def test_daily_mileage_uses_employee_default_and_preserves_other_days_and_monthly_expenses(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    assert c.put(base+'/schedule',headers=HEADERS,json=dict(default_daily_minutes=480,kilometre_unit_cents=40,revision=0)).status_code==204
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(month='2024-01',kind='expense',quantity=1,unit_cents=1000,note='Monthly expense')).status_code==200
    before=c.get(base+'/summary?month=2024-01').json()
    body=dict(month='2024-01',fingerprint=before['fingerprint'],settings_revision=1,days=[dict(day='2024-01-02',minutes=480),dict(day='2024-01-17',minutes=450)],mileage_updates=[dict(day='2024-01-02',quantity='12.5')])
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['minutes']==930 and summary['allowances_cents']==1500
    km=next(x for x in summary['allowances'] if x['kind']=='kilometres')
    assert km['quantity']=='12.5' and km['unit_cents']==40 and km['amount_cents']==500
    assert c.put(base+'/schedule',headers=HEADERS,json=dict(default_daily_minutes=480,kilometre_unit_cents=50,revision=1)).status_code==204
    body['fingerprint']=summary['fingerprint'];body['mileage_updates']=[dict(day='2024-01-02',quantity='10')]
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==409
    body['settings_revision']=2
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    summary=c.get(base+'/summary?month=2024-01').json();assert summary['minutes']==930
    assert next(x for x in summary['allowances'] if x['kind']=='kilometres')['unit_cents']==50
    body.update(fingerprint=summary['fingerprint'],days=[dict(day='2024-01-17',minutes=450)],mileage_updates=[])
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    assert c.get(base+'/summary?month=2024-01').json()['allowances_cents']==1500
    summary=c.get(base+'/summary?month=2024-01').json();body.update(fingerprint=summary['fingerprint'],mileage_updates=[dict(day='2024-01-02',quantity='0')])
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    assert c.get(base+'/summary?month=2024-01').json()['allowances_cents']==1000

def test_daily_mileage_rejects_mixed_rates_atomically_and_can_record_distance_without_reimbursement(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    for rate in (40,50):
        assert c.post(base+'/allowances',headers=HEADERS,json=dict(day='2024-01-03',kind='kilometres',quantity=2,unit_cents=rate,note='Journey')).status_code==200
    summary=c.get(base+'/summary?month=2024-01').json()
    body=dict(month='2024-01',fingerprint=summary['fingerprint'],days=[dict(day='2024-01-03',minutes=480)],mileage_updates=[dict(day='2024-01-03',quantity=5)])
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==409
    assert c.get(base+'/summary?month=2024-01').json()['minutes']==0
    body['mileage_updates']=[dict(day='2024-01-04',quantity=5)]
    assert c.put(base+'/calendar',headers=HEADERS,json=body).status_code==204
    updated=c.get(base+'/summary?month=2024-01').json()
    assert next(x for x in updated['allowances'] if x.get('day')=='2024-01-04')['amount_cents']==0
    for invalid in [[dict(day='2024-02-01',quantity=2)],[dict(day='2024-01-04',quantity=-1)]]:
        assert c.put(base+'/calendar',headers=HEADERS,json=dict(body,mileage_updates=invalid)).status_code==422

def test_usual_kilometres_are_per_employee_and_preserved_by_older_clients(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    defaults=dict(default_daily_minutes=480,kilometre_unit_cents=40,default_daily_kilometres='12.5',revision=0)
    assert c.put(base+'/schedule',headers=HEADERS,json=defaults).status_code==204
    assert c.get(base+'/summary?month=2024-01').json()['employee']['default_daily_kilometres']=='12.5'
    assert c.put(base,headers=HEADERS,json=dict(EMPLOYEE,revision=1)).status_code==200
    assert c.put(base+'/schedule',headers=HEADERS,json=dict(default_daily_minutes=420,revision=2)).status_code==204
    summary=c.get(base+'/summary?month=2024-01').json()
    assert summary['employee']['default_daily_kilometres']=='12.5' and summary['employee']['kilometre_unit_cents']==40
    assert summary['allowances']==[]
    other=c.post('/api/employees/records',headers=HEADERS,json=dict(EMPLOYEE,first_name='Other')).json()['id']
    assert c.get('/api/employees/records/'+other+'/summary?month=2024-01').json()['employee']['default_daily_kilometres']=='0'
    for bad in ['-1','100001','1.001']:
        assert c.put(base+'/schedule',headers=HEADERS,json=dict(defaults,default_daily_kilometres=bad,revision=3)).status_code==422

def test_week_template_does_not_create_presence_and_daily_corrections_only_touch_the_selected_date(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    days=[dict(weekday=i,minutes=60*(i+1),kilometres=str(i+1)) for i in range(7)]
    assert c.put(base+'/weekday-defaults',headers=HEADERS,json=dict(days=days,revision=0)).status_code==204
    original=c.get(base+'/summary?month=2024-01').json()
    assert original['time_entries']==[] and original['allowances']==[]
    assert len(original['employee']['weekday_defaults'])==7
    assert c.put(base+'/weekday-defaults',headers=HEADERS,json=dict(days=days,revision=0)).status_code==409
    assert c.put(base+'/weekday-defaults',headers=HEADERS,json=dict(days=days[:6]+[days[0]],revision=1)).status_code==422
    assert c.post(base+'/time',headers=HEADERS,json=dict(day='2024-01-17',kind='work',duration_minutes=90)).status_code==200
    summary=c.get(base+'/summary?month=2024-01').json();peer=summary['time_entries'][0]
    body=dict(month='2024-01',scope_day='2024-01-02',fingerprint=summary['fingerprint'],settings_revision=1,
              days=[dict(day='2024-01-02',minutes=120)],mileage_updates=[dict(day='2024-01-02',quantity=2)])
    result=c.put(base+'/calendar/day',headers=HEADERS,json=body);assert result.status_code==200,result.text
    saved=result.json();assert saved['minutes']==210
    assert next(x for x in saved['time_entries'] if x['day']=='2024-01-17')==peer
    body.update(fingerprint=saved['fingerprint'],days=[dict(day='2024-01-02',minutes=30)])
    corrected=c.put(base+'/calendar/day',headers=HEADERS,json=body).json();assert corrected['minutes']==120
    assert next(x for x in corrected['time_entries'] if x['day']=='2024-01-17')==peer
    assert c.put(base+'/calendar/day',headers=HEADERS,json=body).status_code==409
    invalid=dict(body,fingerprint=corrected['fingerprint'],days=[dict(day='2024-01-03',minutes=60)])
    assert c.put(base+'/calendar/day',headers=HEADERS,json=invalid).status_code==422
    days[1]['minutes']=300
    assert c.put(base+'/weekday-defaults',headers=HEADERS,json=dict(days=days,revision=1)).status_code==204
    assert c.get(base+'/summary?month=2024-01').json()['minutes']==120
    assert c.put(base,headers=HEADERS,json=dict(EMPLOYEE,revision=2)).status_code==200
    assert c.get(base+'/summary?month=2024-01').json()['employee']['weekday_defaults'][1]['minutes']==300
    sign_in(['work-hr'])
    assert c.put(base+'/weekday-defaults',headers=HEADERS,json=dict(days=days,revision=3)).status_code==404

def test_removing_month_presence_clears_its_automatic_mileage_but_keeps_manual_journeys(rental_browser):
    c,sign_in,_=rental_browser;owner,base=setup(c,sign_in)
    assert c.put(base+'/schedule',headers=HEADERS,json=dict(default_daily_minutes=60,kilometre_unit_cents=40,revision=0)).status_code==204
    initial=c.get(base+'/summary?month=2024-01').json()
    body=dict(month='2024-01',scope_day='2024-01-02',fingerprint=initial['fingerprint'],settings_revision=1,
              days=[dict(day='2024-01-02',minutes=60)],mileage_updates=[dict(day='2024-01-02',quantity=5,automatic_presence=True)])
    saved=c.put(base+'/calendar/day',headers=HEADERS,json=body).json()
    assert saved['minutes']==60 and saved['allowances_cents']==200
    assert c.post(base+'/allowances',headers=HEADERS,json=dict(day='2024-01-02',kind='kilometres',quantity=3,unit_cents=50,note='Independent journey')).status_code==200
    current=c.get(base+'/summary?month=2024-01').json()
    body.update(fingerprint=current['fingerprint'],days=[],mileage_updates=[],clear_automatic_mileage=True)
    removed=c.put(base+'/calendar/day',headers=HEADERS,json=body).json()
    assert removed['minutes']==0 and removed['allowances_cents']==150
    assert len(removed['allowances'])==1 and removed['allowances'][0]['note']=='Independent journey'
