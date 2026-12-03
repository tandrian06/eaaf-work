"""Shared rental authorization is checked independently of application groups."""
import uuid
from concurrent.futures import ThreadPoolExecutor
import os

import pytest

from test_rentals import rental_browser, HEADERS, PROFILE, PROPERTY, setup_rental
from eaaf_work.rentals import Rentals, RentalActor, ReceiptInput
from eaaf_work.sessions import PostgresSessions


def test_invitation_requires_matching_verified_email_and_owner_manages_access(rental_browser):
    client,sign_in,_=rental_browser
    owner=client.synthetic_owner_id
    property_id=setup_rental(client)
    shared={**HEADERS,'X-Rental-Workspace':owner}
    assert client.put('/api/rentals/sharing',headers=HEADERS,json={'name':'Our rentals'}).status_code==204
    invitation=client.post('/api/rentals/sharing/invitations',headers=HEADERS,json={'email':'Partner@Example.test'})
    assert invitation.status_code==201
    invite_id=invitation.json()['id']
    accept='/api/rentals/invitations/'+invite_id+'/accept'
    subject=str(uuid.uuid4())
    member=sign_in(email='partner@example.test',verified=False,existing_subject=subject)
    assert client.get('/api/rentals/workspaces').json()['invitations']==[]
    assert client.post(accept,headers=HEADERS).status_code==403
    sign_in(email='wrong@example.test',verified=True)
    assert client.post(accept,headers=HEADERS).status_code==404
    assert client.get('/api/rentals',headers=shared).status_code==404
    assert sign_in(email='partner@example.test',verified=True,existing_subject=subject)==member
    assert client.get('/api/rentals/workspaces').json()['invitations'][0]['id']==invite_id
    assert client.post(accept,headers=HEADERS).json()['workspace_id']==owner
    assert client.post(accept,headers=HEADERS).status_code==404
    assert client.get('/api/rentals',headers=shared).json()['properties'][0]['id']==property_id
    assert client.get('/api/rentals').json()['properties']==[]
    assert client.put('/api/rentals/sharing',headers=shared,json={'name':'Hijack'}).status_code==403
    assert client.post('/api/rentals/sharing/invitations',headers=shared,json={'email':'outsider@example.test'}).status_code==403
    payment=dict(month='2024-02',paid_on='2024-03-04',payment_confirmed=True)
    issue='/api/rentals/properties/'+property_id+'/receipts'
    receipt=client.post(issue,headers=shared,json=payment)
    assert receipt.status_code==201
    receipt_id=receipt.json()['id']
    row=client.get('/api/rentals',headers=shared).json()['receipts'][0]
    assert row['issued_by']=='partner@example.test'
    # Owner revocation must apply even to a member's already open browser session.
    store=Rentals(PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']))
    assert store.snapshot(owner,property_id,ReceiptInput(**payment),True)['id']==receipt_id
    original=store.download(owner,receipt_id)[0]
    store.remove_member(owner,member)
    assert client.get('/api/rentals',headers=shared).status_code==404
    assert client.get('/api/rentals/receipts/'+receipt_id+'/pdf',headers=shared).status_code==404
    assert client.post(issue,headers=shared,json=payment).status_code==404
    assert store.download(owner,receipt_id)[0]==original


def test_cancelled_and_expired_invitations_cannot_be_accepted(rental_browser):
    client,sign_in,_=rental_browser
    owner=client.synthetic_owner_id
    invite=client.post('/api/rentals/sharing/invitations',headers=HEADERS,json={'email':'partner@example.test'}).json()['id']
    assert client.delete('/api/rentals/sharing/members/'+owner,headers=HEADERS).status_code==409
    assert client.delete('/api/rentals/sharing/invitations/'+invite,headers=HEADERS).status_code==204
    sign_in(email='partner@example.test',verified=True)
    assert client.post('/api/rentals/invitations/'+invite+'/accept',headers=HEADERS).status_code==404
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
        db.execute("UPDATE work_rental_invites SET status='pending',expires_at=0 WHERE id=%s",(invite,))
    assert client.get('/api/rentals/workspaces').json()['invitations']==[]
    assert client.post('/api/rentals/invitations/'+invite+'/accept',headers=HEADERS).status_code==404


def test_concurrent_members_issue_only_one_monthly_receipt(rental_browser):
    client,sign_in,_=rental_browser
    owner=client.synthetic_owner_id
    property_id=setup_rental(client)
    invite=client.post('/api/rentals/sharing/invitations',headers=HEADERS,json={'email':'partner@example.test'}).json()['id']
    member=sign_in(email='partner@example.test',verified=True)
    assert client.post('/api/rentals/invitations/'+invite+'/accept',headers=HEADERS).status_code==200
    store=Rentals(PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']))
    payment=ReceiptInput(month='2024-02',paid_on='2024-03-04',payment_confirmed=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda actor:store.snapshot(actor,property_id,payment,True),[RentalActor(owner,owner),RentalActor(member,owner)]))
    assert results[0]['id']==results[1]['id']
    assert sum(not row['existing'] for row in results)==1
    assert len(store.receipts(RentalActor(member,owner)))==1


def test_private_records_survive_workspace_initialization(rental_browser):
    client,_,_=rental_browser
    property_id=setup_rental(client)
    store=Rentals(PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']))
    store.initialize()
    assert client.get('/api/rentals').json()['properties'][0]['id']==property_id
    spaces=client.get('/api/rentals/workspaces').json()['workspaces']
    assert any(space['id']==client.synthetic_owner_id and space['role']=='owner' for space in spaces)
