"""Gross-income facts: actual receipt dates, source deduplication and workspace access."""
import csv
import os
from io import StringIO
from io import BytesIO
from pypdf import PdfReader

from test_rentals import rental_browser,HEADERS,PROFILE,PROPERTY,setup_rental
from eaaf_work.sessions import PostgresSessions


def payment(month='2024-12',paid_on='2025-01-03',**kwargs):
    return dict(month=month,paid_on=paid_on,rent_cents=99500,charges_cents=8500,payment_confirmed=True,**kwargs)


def test_income_uses_actual_receipt_year_and_counts_rent_plus_charges(rental_browser):
    client,_,_=rental_browser
    prop=setup_rental(client)
    body=payment()
    response=client.post('/api/rentals/properties/'+prop+'/income',headers=HEADERS,json=body)
    assert response.status_code==200
    identifier=response.json()['id']
    assert client.post('/api/rentals/properties/'+prop+'/income',headers=HEADERS,json=body).json()['id']==identifier
    assert client.get('/api/rentals/income?year=2024').json()['totals']['gross_cents']==0
    summary=client.get('/api/rentals/income?year=2025').json()
    assert summary['totals']==dict(rent_cents=99500,charges_cents=8500,gross_cents=108000)
    assert summary['manual']==1 and summary['receipt_backed']==0
    assert summary['months'][0]['gross_cents']==108000
    assert next(x for x in summary['rental_months'] if x['month']=='2024-12')['gross_cents']==108000
    assert next(x for x in summary['rental_months'] if x['month']=='2025-01')['gross_cents']==0
    assert sum(x['gross_cents'] for x in summary['rental_months'])==summary['totals']['gross_cents']
    assert summary['not_a_tax_calculation'] is True
    # Generating the matching document attaches evidence; it does not add income.
    receipt=client.post('/api/rentals/properties/'+prop+'/receipts',headers=HEADERS,
                        json={k:body[k] for k in ('month','paid_on','payment_confirmed')})
    assert receipt.status_code==201
    updated=client.get('/api/rentals/income?year=2025').json()
    assert updated['totals']==summary['totals'] and len(updated['entries'])==1
    assert updated['entries'][0]['id']==identifier and updated['entries'][0]['receipt_id']==receipt.json()['id']
    assert updated['manual']==0 and updated['receipt_backed']==1
    bad=dict(body,rent_cents=100000,revision=0,reason='Correction')
    assert client.put('/api/rentals/properties/'+prop+'/income/'+identifier,headers=HEADERS,json=bad).status_code==409


def test_chart_separates_rental_period_and_received_month_without_changing_year_scope(rental_browser):
    client,_,_=rental_browser
    prop=setup_rental(client)
    url='/api/rentals/properties/'+prop+'/income'
    client.post(url,headers=HEADERS,json=payment(month='2024-10',paid_on='2024-11-03'))
    client.post(url,headers=HEADERS,json=dict(payment(month='2024-11',paid_on='2024-12-02'),rent_cents=100000))
    summary=client.get('/api/rentals/income?year=2024').json()
    received={x['month']:x['gross_cents'] for x in summary['months']}
    rental={x['month']:x['gross_cents'] for x in summary['rental_months']}
    assert received['2024-10']==0 and received['2024-11']==108000 and received['2024-12']==108500
    assert rental['2024-10']==108000 and rental['2024-11']==108500 and rental['2024-12']==0
    assert sum(received.values())==sum(rental.values())==summary['totals']['gross_cents']


def test_preview_is_not_income_but_issued_receipt_is_included(rental_browser):
    client,_,_=rental_browser
    prop=setup_rental(client)
    value=dict(month='2024-01',paid_on='2024-01-05',payment_confirmed=True)
    assert client.post('/api/rentals/properties/'+prop+'/preview',headers=HEADERS,json=value).status_code==200
    assert client.get('/api/rentals/income?year=2024').json()['entries']==[]
    assert client.post('/api/rentals/properties/'+prop+'/receipts',headers=HEADERS,json=value).status_code==201
    summary=client.get('/api/rentals/income?year=2024').json()
    assert summary['totals']['gross_cents']==108000 and summary['receipt_backed']==1
    assert client.delete('/api/rentals/properties/'+prop,headers=HEADERS).status_code==204
    assert client.get('/api/rentals/income?year=2024').json()['totals']==summary['totals']


def test_corrections_require_current_revision_and_do_not_rewrite_receipts(rental_browser):
    client,_,_=rental_browser
    prop=setup_rental(client);url='/api/rentals/properties/'+prop+'/income'
    entry=client.post(url,headers=HEADERS,json=payment()).json();identifier=entry['id']
    changed=dict(payment(paid_on='2024-12-30'),rent_cents=90000,revision=0,reason='Corrected bank statement date and amount')
    assert client.put(url+'/'+identifier,headers=HEADERS,json=changed).status_code==200
    assert client.get('/api/rentals/income?year=2025').json()['entries']==[]
    assert client.get('/api/rentals/income?year=2024').json()['totals']['gross_cents']==98500
    assert client.put(url+'/'+identifier,headers=HEADERS,json=changed).status_code==409
    # Current property amounts/date disagree with the recorded facts: refuse issuance.
    assert client.post('/api/rentals/properties/'+prop+'/receipts',headers=HEADERS,
                       json=dict(month='2024-12',paid_on='2024-12-30',payment_confirmed=True)).status_code==409
    assert client.post('/api/rentals/income/'+identifier+'/void',headers=HEADERS,json=dict(revision=1,reason='Entry was duplicated outside this app')).status_code==204
    assert client.get('/api/rentals/income?year=2024').json()['totals']['gross_cents']==0


def test_export_and_summary_obey_membership_and_do_not_assume_tax_choices(rental_browser):
    client,sign_in,_=rental_browser
    owner=client.synthetic_owner_id
    prop=setup_rental(client)
    assert client.put('/api/rentals/properties/'+prop,headers=HEADERS,
        json=dict(PROPERTY,label='=DANGEROUS()',country_code='FR',rental_type='furnished',tax_regime='micro_bic')).status_code==200
    assert client.post('/api/rentals/properties/'+prop+'/income',headers=HEADERS,json=payment()).status_code==200
    result=client.get('/api/rentals/income?year=2025')
    assert result.json()['properties'][0]['rental_type']=='furnished'
    csv_response=client.get('/api/rentals/income.csv?year=2025')
    assert csv_response.status_code==200 and 'no-store' in csv_response.headers['cache-control']
    rows=list(csv.reader(StringIO(csv_response.text.lstrip('\ufeff')),delimiter=';'))
    assert rows[1][1]=="'=DANGEROUS()" and rows[1][6]=='1080,00'
    sign_in()
    assert client.get('/api/rentals/income?year=2025').json()['entries']==[]
    assert client.get('/api/rentals/income?year=2025',headers={'X-Rental-Workspace':owner}).status_code==404
    assert client.get('/api/rentals/income.csv?year=2025',headers={'X-Rental-Workspace':owner}).status_code==404
    assert client.get('/api/rentals/income?year=1800').status_code==422


def test_known_legacy_receipt_conflict_blocks_export_until_reconciled(rental_browser):
    client,_,_=rental_browser
    prop=setup_rental(client)
    value=dict(month='2024-01',paid_on='2024-01-05',payment_confirmed=True)
    client.post('/api/rentals/properties/'+prop+'/receipts',headers=HEADERS,json=value)
    # Simulate a pre-register conflicting manual entry, not a supported application write.
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
        db.execute('UPDATE work_rental_income SET receipt_id=NULL,rent_cents=90000 WHERE property_id=%s',(prop,))
    assert client.get('/api/rentals/income?year=2024').json()['unlinked_receipts']==1
    assert client.get('/api/rentals/income.csv?year=2024').status_code==409


def test_generate_from_payment_uses_recorded_facts_not_current_rental(rental_browser):
    client,sign_in,_=rental_browser
    prop=setup_rental(client)
    entry=client.post('/api/rentals/properties/'+prop+'/income',headers=HEADERS,json=payment()).json()
    old_total=client.get('/api/rentals/income?year=2025').json()['totals']
    assert client.put('/api/rentals/properties/'+prop,headers=HEADERS,json=dict(PROPERTY,
        tenant_name='Different current tenant',address='Changed address',rent_cents=150000)).status_code==200
    url='/api/rentals/income/'+entry['id']+'/receipt'
    assert client.post(url,headers=HEADERS,json={'revision':0,'payment_confirmed':False}).status_code==422
    assert client.post(url,headers=HEADERS,json={'revision':99,'payment_confirmed':True}).status_code==409
    result=client.post(url,headers=HEADERS,json={'revision':0,'payment_confirmed':True})
    assert result.status_code==201
    pdf=client.get('/api/rentals/receipts/'+result.json()['id']+'/pdf')
    text='\n'.join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
    assert '995,00 EUR' in text and '1 080,00 EUR' in text
    assert PROPERTY['tenant_name'] in text and PROPERTY['address'] in text
    assert 'Different current tenant' not in text and 'Changed address' not in text
    retry=client.post(url,headers=HEADERS,json={'revision':0,'payment_confirmed':True})
    assert retry.status_code==200 and retry.json()['id']==result.json()['id']
    assert client.get('/api/rentals/income?year=2025').json()['totals']==old_total
    sign_in()
    assert client.post(url,headers=HEADERS,json={'revision':0,'payment_confirmed':True}).status_code==404


def test_voided_payment_cannot_generate_and_archived_rental_can(rental_browser):
    client,_,_=rental_browser
    prop=setup_rental(client)
    entry=client.post('/api/rentals/properties/'+prop+'/income',headers=HEADERS,json=payment()).json()
    assert client.post('/api/rentals/income/'+entry['id']+'/void',headers=HEADERS,json={'revision':0,'reason':'Incorrect entry'}).status_code==204
    assert client.post('/api/rentals/income/'+entry['id']+'/receipt',headers=HEADERS,json={'revision':1,'payment_confirmed':True}).status_code==404
    entry=client.post('/api/rentals/properties/'+prop+'/income',headers=HEADERS,json=payment()).json()
    assert client.delete('/api/rentals/properties/'+prop,headers=HEADERS).status_code==204
    assert client.post('/api/rentals/income/'+entry['id']+'/receipt',headers=HEADERS,json={'revision':0,'payment_confirmed':True}).status_code==201
