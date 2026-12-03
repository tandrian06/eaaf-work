"""Recorded monthly cash receipts, never a tax calculation or projected rent."""
import csv
from datetime import date
from io import StringIO
import time
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from .rentals import ReceiptInput
from .conversations import ConversationError


class IncomeInput(ReceiptInput):
    rent_cents: int = Field(strict=True, gt=0, le=100000000)
    charges_cents: int = Field(strict=True, ge=0, le=100000000)
    revision: int = Field(default=0, ge=0)
    note: str = Field(default='', max_length=300)


class CorrectionInput(IncomeInput):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=300)


class VoidInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    revision: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=300)


def initialize(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS work_rental_income (
            id UUID PRIMARY KEY, user_id UUID NOT NULL REFERENCES work_users(id) ON DELETE CASCADE,
            property_id UUID NOT NULL REFERENCES work_rental_properties(id), month TEXT NOT NULL, paid_on DATE NOT NULL,
            rent_cents BIGINT NOT NULL CHECK(rent_cents>0), charges_cents BIGINT NOT NULL CHECK(charges_cents>=0),
            data JSONB NOT NULL, receipt_id UUID UNIQUE REFERENCES work_rental_receipts(id),
            created_by UUID REFERENCES work_users(id) ON DELETE SET NULL, created_at BIGINT NOT NULL,
            updated_at BIGINT NOT NULL, revision INTEGER NOT NULL DEFAULT 0, active BOOLEAN NOT NULL DEFAULT true
        );
        CREATE UNIQUE INDEX IF NOT EXISTS work_rental_income_period ON work_rental_income(property_id,month) WHERE active;
        CREATE INDEX IF NOT EXISTS work_rental_income_year ON work_rental_income(user_id,paid_on) WHERE active;
        CREATE TABLE IF NOT EXISTS work_rental_income_changes (
            id UUID PRIMARY KEY, income_id UUID NOT NULL REFERENCES work_rental_income(id) ON DELETE CASCADE,
            actor_id UUID REFERENCES work_users(id) ON DELETE SET NULL, before_data JSONB NOT NULL,
            after_data JSONB NOT NULL, reason TEXT NOT NULL, created_at BIGINT NOT NULL
        );
    ''')
    sync_receipts(db)


def sync_receipts(db, user=None):
    # Existing immutable receipts attest declared full payment. Reuse IDs and never double-count.
    db.execute('''INSERT INTO work_rental_income
        (id,user_id,property_id,month,paid_on,rent_cents,charges_cents,data,receipt_id,created_by,created_at,updated_at)
        SELECT id,user_id,property_id,month,paid_on,(snapshot->>'rent_cents')::bigint,(snapshot->>'charges_cents')::bigint,
            jsonb_build_object('property_name',snapshot->>'property_name','tenant_name',snapshot->>'tenant_name',
                'rental_address',snapshot->>'rental_address','note','From saved receipt'),
            id,issued_by,created_at,created_at
        FROM work_rental_receipts WHERE (%s::uuid IS NULL OR user_id=%s) ON CONFLICT DO NOTHING''', (user,user))


def item(row):
    return dict(id=str(row['id']),property_id=str(row['property_id']),month=row['month'],paid_on=row['paid_on'].isoformat(),
                rent_cents=row['rent_cents'],charges_cents=row['charges_cents'],total_cents=row['rent_cents']+row['charges_cents'],
                property_name=row['data']['property_name'],tenant_name=row['data']['tenant_name'],note=row['data'].get('note',''),
                rental_address=row['data'].get('rental_address'),
                receipt_id=str(row['receipt_id']) if row['receipt_id'] else None,revision=row['revision'],active=row['active'])


class Income:
    def __init__(self,rentals):
        self.rentals=rentals

    def save(self,actor,property_id,value,identifier=None):
        value.validate_payment()
        actor=self.rentals.actor(actor)
        with self.rentals.sessions.connect() as db:
            workspace=self.rentals.scope(db,actor)
            property_row=self.rentals.owned_property(db,workspace,property_id)
            sync_receipts(db,workspace)
            previous=db.execute('SELECT * FROM work_rental_income WHERE user_id=%s AND property_id=%s AND month=%s AND active FOR UPDATE',
                                (workspace,property_id,value.month)).fetchone()
            details=property_row['data']
            data=dict(property_name=details['label'],tenant_name=details['tenant_name'],rental_address=details['address'],note=value.note)
            now=int(time.time()*1000)
            if identifier:
                if not previous or str(previous['id'])!=str(identifier):
                    raise ConversationError(404,'Recorded payment not found')
                if previous['receipt_id']:
                    raise ConversationError(409,'This payment is backed by an issued receipt and cannot be changed here')
                if previous['revision']!=value.revision:
                    raise ConversationError(409,'This payment changed. Reload the register before correcting it')
                data=dict(previous['data'],note=value.note)
                db.execute('UPDATE work_rental_income SET paid_on=%s,rent_cents=%s,charges_cents=%s,data=%s,updated_at=%s,revision=revision+1 WHERE id=%s',
                           (value.paid_on,value.rent_cents,value.charges_cents,Jsonb(data),now,identifier))
                current=db.execute('SELECT * FROM work_rental_income WHERE id=%s',(identifier,)).fetchone()
                db.execute('INSERT INTO work_rental_income_changes VALUES (%s,%s,%s,%s,%s,%s,%s)',
                           (str(uuid4()),identifier,actor.user_id,Jsonb(item(previous)),Jsonb(item(current)),value.reason,now))
            else:
                if previous:
                    same=(previous['paid_on']==value.paid_on and previous['rent_cents']==value.rent_cents and previous['charges_cents']==value.charges_cents)
                    if same:return item(previous)
                    raise ConversationError(409,'A payment is already recorded for this rental month. Edit that entry instead of creating a duplicate')
                identifier=str(uuid4())
                db.execute('''INSERT INTO work_rental_income
                    (id,user_id,property_id,month,paid_on,rent_cents,charges_cents,data,created_by,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                    (identifier,workspace,property_id,value.month,value.paid_on,value.rent_cents,value.charges_cents,Jsonb(data),actor.user_id,now,now))
                current=db.execute('SELECT * FROM work_rental_income WHERE id=%s',(identifier,)).fetchone()
            return item(current)

    def receipt(self,actor,identifier,revision,confirmed):
        if not confirmed:
            raise ConversationError(422,'Confirm the recorded payment details before generating its receipt')
        with self.rentals.sessions.connect() as db:
            workspace=self.rentals.scope(db,actor)
            row=db.execute('SELECT property_id,month,paid_on FROM work_rental_income WHERE id=%s AND user_id=%s AND active',
                           (identifier,workspace)).fetchone()
            if not row:raise ConversationError(404,'Recorded payment not found')
        # Snapshot rechecks scope, active status and revision under the property/payment locks.
        return self.rentals.snapshot(actor,row['property_id'],ReceiptInput(month=row['month'],paid_on=row['paid_on'],payment_confirmed=True),
                                     True,income_id=identifier,income_revision=revision)

    def void(self,actor,identifier,value):
        actor=self.rentals.actor(actor)
        with self.rentals.sessions.connect() as db:
            workspace=self.rentals.scope(db,actor)
            # Lock property first, just as record/issue do, to avoid edit/issue lock inversion.
            found=db.execute('SELECT property_id FROM work_rental_income WHERE id=%s AND user_id=%s AND active',(identifier,workspace)).fetchone()
            if not found:raise ConversationError(404,'Recorded payment not found')
            self.rentals.owned_property(db,workspace,found['property_id'],active=False)
            previous=db.execute('SELECT * FROM work_rental_income WHERE id=%s AND user_id=%s AND active FOR UPDATE',(identifier,workspace)).fetchone()
            if not previous:raise ConversationError(404,'Recorded payment not found')
            if previous['receipt_id']:raise ConversationError(409,'A receipt-backed payment cannot be removed here')
            if previous['revision']!=value.revision:raise ConversationError(409,'This payment changed. Reload it first')
            db.execute('UPDATE work_rental_income SET active=false,revision=revision+1,updated_at=%s WHERE id=%s',(int(time.time()*1000),identifier))
            db.execute('INSERT INTO work_rental_income_changes VALUES (%s,%s,%s,%s,%s,%s,%s)',
                       (str(uuid4()),identifier,actor.user_id,Jsonb(item(previous)),Jsonb(dict(active=False)),value.reason,int(time.time()*1000)))

    def annual(self,actor,year):
        with self.rentals.sessions.connect() as db:
            workspace=self.rentals.scope(db,actor)
            sync_receipts(db,workspace)
            rows=db.execute('''SELECT * FROM work_rental_income WHERE user_id=%s AND active AND paid_on>=%s AND paid_on<%s ORDER BY paid_on,property_id,month''',
                            (workspace,date(year,1,1),date(year+1,1,1))).fetchall()
            properties=db.execute('SELECT id,data,active FROM work_rental_properties WHERE user_id=%s ORDER BY created_at,id',(workspace,)).fetchall()
            unlinked=db.execute('''SELECT count(*) AS n FROM work_rental_receipts r LEFT JOIN work_rental_income i ON i.receipt_id=r.id AND i.active
                WHERE r.user_id=%s AND r.paid_on>=%s AND r.paid_on<%s AND i.id IS NULL''',(workspace,date(year,1,1),date(year+1,1,1))).fetchone()['n']
            entries=[item(row) for row in rows]
            totals=dict(rent_cents=sum(x['rent_cents'] for x in entries),charges_cents=sum(x['charges_cents'] for x in entries))
            totals['gross_cents']=totals['rent_cents']+totals['charges_cents']
            groups=[]
            for property_row in properties:
                identifier=str(property_row['id']);details=property_row['data'];selected=[x for x in entries if x['property_id']==identifier]
                groups.append(dict(id=identifier,label=details['label'],active=property_row['active'],country_code=details.get('country_code',''),
                    rental_type=details.get('rental_type','unspecified'),tax_regime=details.get('tax_regime','unspecified'),
                    payments=len(selected),rent_cents=sum(x['rent_cents'] for x in selected),charges_cents=sum(x['charges_cents'] for x in selected),
                    gross_cents=sum(x['total_cents'] for x in selected)))
            months=[dict(month=f'{year}-{month:02d}',gross_cents=sum(x['total_cents'] for x in entries if x['paid_on'].startswith(f'{year}-{month:02d}'))) for month in range(1,13)]
            # Keep the selected cash-year scope, including rental periods outside that year.
            periods={f'{year}-{month:02d}':0 for month in range(1,13)}
            for entry in entries:periods[entry['month']]=periods.get(entry['month'],0)+entry['total_cents']
            rental_months=[dict(month=month,gross_cents=amount) for month,amount in sorted(periods.items())]
            return dict(year=year,currency='EUR',basis='recorded_payment_date',totals=totals,properties=groups,months=months,rental_months=rental_months,entries=entries,
                receipt_backed=sum(bool(x['receipt_id']) for x in entries),manual=sum(not x['receipt_id'] for x in entries),
                unlinked_receipts=unlinked,not_a_tax_calculation=True)


def csv_export(summary):
    output=StringIO(newline='');writer=csv.writer(output,delimiter=';')
    writer.writerow(['Année encaissement','Logement','Période loyer','Date encaissement','Loyer EUR','Charges EUR','Total brut EUR','Source','Référence paiement'])
    def safe(value):
        value=str(value)
        return "'"+value if value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')) else value
    def amount(cents):return f'{cents//100},{cents%100:02d}'
    for row in summary['entries']:
        writer.writerow([summary['year'],safe(row['property_name']),row['month'],row['paid_on'],amount(row['rent_cents']),amount(row['charges_cents']),
                         amount(row['total_cents']),'Quittance' if row['receipt_id'] else 'Saisie confirmée',row['id']])
    return '\ufeff'+output.getvalue()
