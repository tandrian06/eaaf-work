"""User-owned rentals and immutable monthly rent receipts. Amounts are integer cents."""
import calendar
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
import re
from string import Formatter
import time
from uuid import uuid4
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .conversations import ConversationError

FIELDS = ('landlord_name', 'landlord_address', 'property_name', 'rental_address',
          'tenant_name', 'period_start', 'period_end', 'rent', 'charges', 'total',
          'paid_on', 'issued_on', 'receipt_number')
DEFAULT_TEMPLATE = (
    'Je soussigné(e), {landlord_name}, demeurant {landlord_address}, reconnais avoir reçu de '
    '{tenant_name}, pour le logement situé {rental_address}, le paiement intégral du loyer '
    'et des charges pour la période du {period_start} au {period_end}.\n\n'
    'Loyer : {rent}\nCharges : {charges}\nTotal reçu : {total}\n'
    'Date du paiement : {paid_on}\n\n'
    'La présente quittance est établie sous réserve de tous les droits du bailleur '
    'et ne vaut pas renonciation aux sommes éventuellement dues pour d’autres périodes.\n\n'
    'Établie le {issued_on}, par {landlord_name}.'
)


def today():
    return datetime.now(ZoneInfo('Europe/Paris')).date()


def validate_template(text):
    try:
        fields = set()
        for _, name, spec, conversion in Formatter().parse(text):
            if name is not None:
                if name not in FIELDS or spec or conversion:
                    raise ValueError()
                fields.add(name)
        if not {'landlord_name', 'tenant_name', 'rental_address', 'period_start', 'period_end',
                'rent', 'charges', 'total', 'paid_on'} <= fields:
            raise ValueError()
    except ValueError:
        raise ConversationError(422, 'Keep the required placeholders and use only the listed fields') from None
    return text


class RentalInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=600)
    tenant_name: str = Field(min_length=1, max_length=250)
    rent_cents: int = Field(strict=True, gt=0, le=100000000)
    charges_cents: int = Field(strict=True, ge=0, le=100000000)


class LandlordInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    landlord_name: str = Field(min_length=1, max_length=250)
    landlord_address: str = Field(min_length=1, max_length=600)
    receipt_template: str = Field(min_length=1, max_length=8000)


class ReceiptInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    month: str = Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
    paid_on: date
    payment_confirmed: StrictBool

    def validate_payment(self):
        year, month = map(int, self.month.split('-'))
        if not 2000 <= year <= today().year + 1:
            raise ConversationError(422, 'Choose a supported rental period')
        if not self.payment_confirmed:
            raise ConversationError(422, 'Confirm full payment of the rent and charges before issuing a receipt')
        if not date(2000, 1, 1) <= self.paid_on <= today():
            raise ConversationError(422, 'Enter the actual payment date, no later than today')
        return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def euros(cents):
    return f'{cents // 100:,}'.replace(',', ' ') + f',{cents % 100:02d} EUR'


def document(snapshot, template, draft=False):
    """Deterministic escaped text, embedded fonts, no model-generated arithmetic."""
    from reportlab import __file__ as reportlab_file
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    if 'ReceiptSans' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('ReceiptSans', str(Path(reportlab_file).parent / 'fonts/Vera.ttf')))
    values = {key: str(snapshot.get(key, '')) for key in FIELDS}
    for key in ('rent', 'charges', 'total'):
        values[key] = euros(snapshot[key + '_cents'])
    for key in ('period_start', 'period_end', 'paid_on', 'issued_on'):
        values[key] = date.fromisoformat(snapshot[key]).strftime('%d/%m/%Y')
    style = ParagraphStyle('receipt', fontName='ReceiptSans', fontSize=10, leading=16, spaceAfter=12)
    title = ParagraphStyle('receipt-title', parent=style, fontSize=21, leading=28, textColor=colors.HexColor('#244a71'))
    small = ParagraphStyle('receipt-small', parent=style, fontSize=8, leading=12, textColor=colors.HexColor('#687789'))
    def p(value, selected=style):
        return Paragraph(escape(str(value)).replace('\n', '<br/>'), selected)
    stream = BytesIO()
    pdf = SimpleDocTemplate(stream, pagesize=A4, rightMargin=48, leftMargin=48, topMargin=46, bottomMargin=48,
                            title='Quittance de loyer - ' + snapshot['month'], author=snapshot['landlord_name'])
    story = [p('APERÇU - NON ÉMISE' if draft else 'QUITTANCE DE LOYER', title),
             p('Référence : ' + snapshot['receipt_number'], small), Spacer(1, 12)]
    story += [p('BAILLEUR', small), p(snapshot['landlord_name'] + '\n' + snapshot['landlord_address']),
              p('LOCATAIRE ET LOGEMENT', small), p(snapshot['tenant_name'] + '\n' + snapshot['rental_address']),
              p('Période : ' + values['period_start'] + ' au ' + values['period_end'])]
    rows = [[p('Loyer hors charges'), p(values['rent'])], [p('Charges'), p(values['charges'])],
            [p('Total payé'), p(values['total'])], [p('Date du paiement'), p(values['paid_on'])]]
    table = Table(rows, colWidths=[305, 190], hAlign='LEFT')
    table.setStyle(TableStyle([('BACKGROUND', (0, 2), (-1, 2), colors.HexColor('#eaf1f8')),
                               ('LINEBELOW', (0, 0), (-1, -1), .4, colors.HexColor('#dce3eb')),
                               ('LEFTPADDING', (0, 0), (-1, -1), 10), ('TOPPADDING', (0, 0), (-1, -1), 8)]))
    story += [table, Spacer(1, 24), p(template.format_map(values)),
              Spacer(1, 12), p('Établie le ' + values['issued_on'] + '. Paiement intégral déclaré par le bailleur.', small)]
    pdf.build(story)
    return stream.getvalue()


def extract_example(content, filename):
    if not content or len(content) > 2 * 1024 * 1024:
        raise ConversationError(422, 'Choose a PDF or UTF-8 text file smaller than 2 MB')
    try:
        if filename.lower().endswith('.txt'):
            text = content.decode('utf-8-sig')
        elif filename.lower().endswith('.pdf') and content.startswith(b'%PDF-'):
            from pypdf import PdfReader, apply_configuration
            # Context-local bounds; do not mutate removed legacy constants or other readers.
            with apply_configuration(zlib_maximum_output_length=2 * 1024 * 1024,
                                     maximum_declared_stream_length=2 * 1024 * 1024,
                                     stream_decoding_work_maximum_length=16 * 1024 * 1024,
                                     page_tree_maximum_entries=1000, page_tree_maximum_page_entries=1000):
                reader = PdfReader(BytesIO(content))
                if reader.is_encrypted or not 1 <= len(reader.pages) <= 5:
                    raise ValueError()
                text = '\n'.join(page.extract_text() or '' for page in reader.pages)
        else:
            raise ValueError()
        if not 20 <= len(text.strip()) <= 12000:
            raise ValueError()
        return text.strip()
    except Exception:
        raise ConversationError(422, 'Could not read the example. Use a text PDF of 1–5 pages or paste/export it as UTF-8 text; scanned images are not supported') from None


class Rentals:
    def __init__(self, sessions):
        self.sessions = sessions

    def initialize(self):
        with self.sessions.connect() as db:
            db.execute('SELECT pg_advisory_xact_lock(1161904454, 6)')
            db.execute('''
                CREATE TABLE IF NOT EXISTS work_rental_profiles (
                    user_id UUID PRIMARY KEY REFERENCES work_users(id) ON DELETE CASCADE,
                    landlord_name TEXT NOT NULL, landlord_address TEXT NOT NULL,
                    receipt_template TEXT NOT NULL, example_name TEXT, example_text TEXT,
                    updated_at BIGINT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS work_rental_properties (
                    id UUID PRIMARY KEY, user_id UUID NOT NULL REFERENCES work_users(id) ON DELETE CASCADE,
                    data JSONB NOT NULL, active BOOLEAN NOT NULL DEFAULT true,
                    created_at BIGINT NOT NULL, updated_at BIGINT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS work_rental_properties_owner ON work_rental_properties(user_id);
                CREATE TABLE IF NOT EXISTS work_rental_receipts (
                    id UUID PRIMARY KEY, user_id UUID NOT NULL REFERENCES work_users(id) ON DELETE CASCADE,
                    property_id UUID NOT NULL REFERENCES work_rental_properties(id), month TEXT NOT NULL,
                    paid_on DATE NOT NULL, snapshot JSONB NOT NULL, pdf BYTEA NOT NULL, created_at BIGINT NOT NULL,
                    UNIQUE(property_id,month)
                );
                CREATE INDEX IF NOT EXISTS work_rental_receipts_owner ON work_rental_receipts(user_id,created_at DESC);
            ''')

    def profile(self, user):
        with self.sessions.connect() as db:
            row = db.execute('SELECT * FROM work_rental_profiles WHERE user_id=%s', (user,)).fetchone()
            return dict(landlord_name=row['landlord_name'], landlord_address=row['landlord_address'],
                        receipt_template=row['receipt_template'], example_name=row['example_name']) if row else dict(
                            landlord_name='', landlord_address='', receipt_template=DEFAULT_TEMPLATE, example_name=None)

    def save_profile(self, user, value):
        validate_template(value.receipt_template)
        with self.sessions.connect() as db:
            db.execute('''INSERT INTO work_rental_profiles (user_id,landlord_name,landlord_address,receipt_template,updated_at)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET landlord_name=EXCLUDED.landlord_name,
                landlord_address=EXCLUDED.landlord_address,receipt_template=EXCLUDED.receipt_template,updated_at=EXCLUDED.updated_at''',
                (user, value.landlord_name, value.landlord_address, value.receipt_template, int(time.time()*1000)))
        return self.profile(user)

    def example(self, user, filename=None, text=None):
        with self.sessions.connect() as db:
            if text is not None:
                result = db.execute('UPDATE work_rental_profiles SET example_name=%s,example_text=%s WHERE user_id=%s',
                                    (filename, text, user))
                if not result.rowcount:
                    raise ConversationError(409, 'Save the landlord details before adding an example')
            row = db.execute('SELECT example_name,example_text FROM work_rental_profiles WHERE user_id=%s', (user,)).fetchone()
            if not row or not row['example_text']:
                raise ConversationError(404, 'Add a receipt example first')
            return dict(row)

    def properties(self, user):
        with self.sessions.connect() as db:
            rows = db.execute('SELECT id,data FROM work_rental_properties WHERE user_id=%s AND active ORDER BY created_at,id', (user,)).fetchall()
            return [dict(id=str(row['id']), **row['data']) for row in rows]

    @staticmethod
    def owned_property(db, user, identifier, active=True):
        row = db.execute('SELECT * FROM work_rental_properties WHERE id=%s AND user_id=%s' + (' AND active' if active else '') + ' FOR UPDATE',
                         (identifier, user)).fetchone()
        if not row:
            raise ConversationError(404, 'Rental not found')
        return row

    def save_property(self, user, value, identifier=None):
        now = int(time.time()*1000)
        with self.sessions.connect() as db:
            # Serialize edits and the bounded property count for one owner.
            db.execute('SELECT id FROM work_users WHERE id=%s FOR UPDATE', (user,))
            if identifier:
                self.owned_property(db, user, identifier)
                db.execute('UPDATE work_rental_properties SET data=%s,updated_at=%s WHERE id=%s AND user_id=%s',
                           (Jsonb(value.model_dump()), now, identifier, user))
            else:
                count = db.execute('SELECT count(*) AS n FROM work_rental_properties WHERE user_id=%s AND active', (user,)).fetchone()['n']
                if count >= 50:
                    raise ConversationError(409, 'This workspace supports up to 50 active rentals')
                identifier = str(uuid4())
                db.execute('INSERT INTO work_rental_properties VALUES (%s,%s,%s,true,%s,%s)',
                           (identifier, user, Jsonb(value.model_dump()), now, now))
        return dict(id=str(identifier), **value.model_dump())

    def archive(self, user, identifier):
        with self.sessions.connect() as db:
            self.owned_property(db, user, identifier)
            db.execute('UPDATE work_rental_properties SET active=false WHERE id=%s AND user_id=%s', (identifier, user))

    def snapshot(self, user, identifier, value, persist=False):
        start, end = value.validate_payment()
        with self.sessions.connect() as db:
            property_row = self.owned_property(db, user, identifier)
            profile = db.execute('SELECT * FROM work_rental_profiles WHERE user_id=%s FOR SHARE', (user,)).fetchone()
            if not profile:
                raise ConversationError(409, 'Save the landlord details first')
            previous = db.execute('SELECT id,paid_on FROM work_rental_receipts WHERE user_id=%s AND property_id=%s AND month=%s',
                                  (user, identifier, value.month)).fetchone()
            if previous and persist:
                if previous['paid_on'] != value.paid_on:
                    raise ConversationError(409, 'A receipt already exists for this month with another payment date. Download the original from history')
                return dict(id=str(previous['id']), existing=True)
            details = property_row['data']
            receipt_id = str(uuid4())
            snapshot = dict(landlord_name=profile['landlord_name'], landlord_address=profile['landlord_address'],
                            property_name=details['label'], rental_address=details['address'], tenant_name=details['tenant_name'],
                            rent_cents=details['rent_cents'], charges_cents=details['charges_cents'],
                            total_cents=details['rent_cents']+details['charges_cents'], month=value.month,
                            period_start=start.isoformat(), period_end=end.isoformat(), paid_on=value.paid_on.isoformat(),
                            issued_on=today().isoformat(), receipt_number=value.month + '-' + receipt_id[:8].upper())
            validate_template(profile['receipt_template'])
            pdf = document(snapshot, profile['receipt_template'], draft=not persist)
            if not persist:
                return pdf
            db.execute('INSERT INTO work_rental_receipts VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                       (receipt_id, user, identifier, value.month, value.paid_on, Jsonb(snapshot), pdf, int(time.time()*1000)))
            return dict(id=receipt_id, existing=False)

    def receipts(self, user):
        with self.sessions.connect() as db:
            rows = db.execute('SELECT id,month,paid_on,snapshot FROM work_rental_receipts WHERE user_id=%s ORDER BY created_at DESC LIMIT 100', (user,)).fetchall()
            return [dict(id=str(row['id']), month=row['month'], paid_on=row['paid_on'].isoformat(),
                         property_name=row['snapshot']['property_name'], total_cents=row['snapshot']['total_cents']) for row in rows]

    def download(self, user, identifier):
        with self.sessions.connect() as db:
            row = db.execute('SELECT pdf,month FROM work_rental_receipts WHERE id=%s AND user_id=%s', (identifier, user)).fetchone()
            if not row:
                raise ConversationError(404, 'Receipt not found')
            return bytes(row['pdf']), row['month']
