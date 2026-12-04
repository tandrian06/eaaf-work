"""Generic receipt wording library; custom publication requires explicit human review."""
import hashlib
import time
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel,ConfigDict,Field,StrictBool
from .rentals import DEFAULT_TEMPLATE,validate_template
from .conversations import ConversationError

BUILTINS=[
    dict(id='standard-fr',title='Standard · French',description='A complete French receipt wording with a blank signature area.',
         content=DEFAULT_TEMPLATE,signature_enabled=True,language='fr',builtin=True),
    dict(id='concise-fr',title='Concise · French',description='Short wording and the same rent, charges and payment information.',content=(
        'Bailleur : {landlord_name}, {landlord_address}.\nLocataire : {tenant_name}.\n'
        'Logement : {rental_address}.\n\n'
        'La présente quittance atteste le paiement intégral pour la période du {period_start} au {period_end}.\n'
        'Loyer : {rent}. Charges : {charges}. Total reçu : {total}.\n'
        'Paiement reçu le {paid_on}.\nÉtablie le {issued_on}, par {landlord_name}.'),
         signature_enabled=True,language='fr',builtin=True),
    dict(id='formal-fr',title='Letter style · French',description='A first-person acknowledgement, with a blank space to sign.',content=(
        'Je soussigné(e), {landlord_name}, domicilié(e) {landlord_address}, atteste avoir reçu de {tenant_name} '
        'la somme de {total} le {paid_on}, correspondant au paiement intégral du loyer et des charges du '
        'logement situé {rental_address}, pour la période du {period_start} au {period_end}.\n\n'
        'Détail du paiement : loyer hors charges {rent} ; charges {charges}.\n\n'
        'Quittance établie le {issued_on}.\n{landlord_name}.'),signature_enabled=True,language='fr',builtin=True)
]


class ProposalInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    title: str=Field(min_length=3,max_length=100)
    description: str=Field(min_length=3,max_length=300)
    content: str=Field(min_length=1,max_length=8000)
    signature_enabled: StrictBool=True
    no_personal_data_confirmed: StrictBool


class ReviewInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    decision: Literal['publish','reject','withdraw']
    no_personal_data_confirmed: StrictBool=False


def initialize(db):
    db.execute('''CREATE TABLE IF NOT EXISTS work_receipt_template_proposals (
        id UUID PRIMARY KEY, workspace_id UUID NOT NULL REFERENCES work_rental_workspaces(id) ON DELETE CASCADE,
        submitted_by UUID REFERENCES work_users(id) ON DELETE SET NULL, title TEXT NOT NULL, description TEXT NOT NULL,
        content TEXT NOT NULL, signature_enabled BOOLEAN NOT NULL, fingerprint TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending','published','rejected','withdrawn')),
        created_at BIGINT NOT NULL, reviewed_by UUID REFERENCES work_users(id) ON DELETE SET NULL, reviewed_at BIGINT,
        UNIQUE(workspace_id,fingerprint)
    )''')


def visible(row,include_status=False):
    result=dict(id=str(row['id']),title=row['title'],description=row['description'],content=row['content'],
                signature_enabled=row['signature_enabled'],language='fr',builtin=False)
    if include_status:result['status']=row['status']
    return result


class Templates:
    def __init__(self,rentals):self.rentals=rentals

    def library(self,actor,admin=False):
        actor=self.rentals.actor(actor)
        with self.rentals.sessions.connect() as db:
            workspace=self.rentals.scope(db,actor)
            published=db.execute("SELECT * FROM work_receipt_template_proposals WHERE status='published' ORDER BY reviewed_at DESC LIMIT 100").fetchall()
            own=db.execute('SELECT * FROM work_receipt_template_proposals WHERE workspace_id=%s ORDER BY created_at DESC LIMIT 50',(workspace,)).fetchall() if workspace==actor.user_id else []
            review=db.execute("SELECT * FROM work_receipt_template_proposals WHERE status IN ('pending','published') ORDER BY created_at DESC LIMIT 100").fetchall() if admin else []
            return dict(templates=BUILTINS+[visible(row) for row in published],proposals=[visible(row,True) for row in own],
                        review_queue=[visible(row,True) for row in review],can_propose=workspace==actor.user_id,can_review=admin)

    def propose(self,actor,value):
        if not value.no_personal_data_confirmed:raise ConversationError(422,'Review the title, description and wording and confirm that all personal information has been removed')
        validate_template(value.content)
        actor=self.rentals.actor(actor)
        digest=hashlib.sha256((value.title+'\n'+value.description+'\n'+value.content+'\n'+str(value.signature_enabled)).encode()).hexdigest()
        with self.rentals.sessions.connect() as db:
            workspace=self.rentals.scope(db,actor,manage=True)
            previous=db.execute('SELECT id,status FROM work_receipt_template_proposals WHERE workspace_id=%s AND fingerprint=%s',(workspace,digest)).fetchone()
            if previous:return dict(id=str(previous['id']),status=previous['status'])
            count=db.execute("SELECT count(*) AS n FROM work_receipt_template_proposals WHERE workspace_id=%s AND status='pending'",(workspace,)).fetchone()['n']
            if count>=10:raise ConversationError(409,'This workspace already has ten pending template proposals')
            identifier=str(uuid4())
            db.execute('''INSERT INTO work_receipt_template_proposals
                (id,workspace_id,submitted_by,title,description,content,signature_enabled,fingerprint,status,created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s)''',
                (identifier,workspace,actor.user_id,value.title,value.description,value.content,value.signature_enabled,digest,int(time.time()*1000)))
            return dict(id=identifier,status='pending')

    def review(self,actor,identifier,value,admin=False):
        if not admin:raise ConversationError(403,'Only a Work administrator can review the shared template library')
        actor=self.rentals.actor(actor)
        with self.rentals.sessions.connect() as db:
            self.rentals.scope(db,actor)
            db.execute('SELECT pg_advisory_xact_lock(1161904454,7)')
            row=db.execute('SELECT * FROM work_receipt_template_proposals WHERE id=%s FOR UPDATE',(identifier,)).fetchone()
            if not row:raise ConversationError(404,'Template proposal not found')
            if value.decision=='publish':
                if not value.no_personal_data_confirmed:raise ConversationError(422,'Confirm the full proposal contains no personal data before publication')
                if row['status']!='pending':raise ConversationError(409,'Only a pending proposal can be published')
                validate_template(row['content'])
                count=db.execute("SELECT count(*) AS n FROM work_receipt_template_proposals WHERE status='published'").fetchone()['n']
                if count>=100:raise ConversationError(409,'Withdraw an older shared template before publishing another')
                status='published'
            elif value.decision=='withdraw':
                if row['status']!='published':raise ConversationError(409,'Only a published template can be withdrawn')
                status='withdrawn'
            else:
                if row['status']!='pending':raise ConversationError(409,'Only a pending proposal can be rejected')
                status='rejected'
            db.execute('UPDATE work_receipt_template_proposals SET status=%s,reviewed_by=%s,reviewed_at=%s WHERE id=%s',
                       (status,actor.user_id,int(time.time()*1000),identifier))
            return dict(id=str(identifier),status=status)
