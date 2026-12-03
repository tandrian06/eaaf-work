# Rental dashboard and gross-receipt preparation

**My Rentals → Dashboard** shows recorded rent, charges and their gross total,
by calendar year received, month and rental. **Tax preparation** is a linked view
of the same register, workspace permissions and CSV export. It does not calculate
tax, deductions, allowances or amounts to enter in a particular return box.

The Dashboard chart has **Group payments by → Month received / Rental month**.
Both views use payments received in the selected calendar year: switching changes
the chart grouping, not the annual totals, register or CSV. Rent for October paid
in November appears under November in the first view and October in the second.
Rental periods from another year are shown as additional labelled buckets rather
than silently dropping their amounts. The year selector remains **Year received**.
Tax preparation always groups by the actual month received, independently of the
Dashboard preference. A note immediately above the chart explains the active basis.

Set each rental's country (two-letter code), furnished/unfurnished type and
optional tax-regime classification in **Rentals & receipts → Edit details**.
Nothing is inferred for existing properties or other users. For French furnished
rentals under micro-BIC, the preparation view highlights recorded rent plus
tenant charges, following the [French tax authority guidance](https://www.impots.gouv.fr/particulier/questions/dois-je-declarer-les-loyers-de-ma-location-meublee-en-incluant-les-charges).
Other countries/regimes still get the cash summary, not an automatically selected
tax treatment. Classifications reflect the property's current settings; they are
not a year-specific history of tax elections or ownership shares.

## Record actual receipts, not expected rent

An issued receipt automatically feeds the register. A preview does not. Historical
issued receipts are backfilled idempotently from their saved amounts and payment
dates. To fill gaps, **Record monthly payment** stores an explicitly confirmed
full monthly payment without generating an old PDF. Enter the amounts and actual
receipt date, even if they differ from today's rent. December rent received in
January belongs in January's calendar-year cash summary.

One active payment per rental/month prevents duplicate entries across members.
Generating a receipt after recording its payment attaches the document to that
entry when dates and amounts match. A mismatch is refused instead of rewriting
cash facts. An unlinked legacy receipt is flagged for reconciliation and never
silently treated as covered by a conflicting manual entry.

In **Payments received in this year**, choose **Generate receipt** on a payment
without a document. Review its prefilled confirmation: no period, date or amount
needs to be typed again. This action uses the recorded payment's amounts and
saved tenant/property details, even after the current rental changes. New payment
records also save the rental address; older records without that field use the
stored rental address, as noted in the confirmation. Landlord details and wording
come from the current workspace template. Archived rentals can still issue a
receipt from their recorded payment. Once linked, the button becomes **Download
receipt**. Repeated/concurrent generation returns the same saved document and
does not change gross-income totals. A changed or removed payment is rejected
until the user reloads and reviews the current details.

Manual entries can be corrected with a reason and current revision, or removed
from totals with a retained audit entry. Receipt-backed entries are locked: this
feature does not alter an issued PDF or implement financial-document cancellation.
Archived rentals remain in historical totals. Annual queries/export read the full
selected-year register, independently of the 100-document receipt-history list.

## Meaning and limits of the totals

This is **recorded gross cash receipts**, not projected annual rent, bank-verified
income or a guarantee of a complete tax declaration. Reconcile against bank records
and all other income before using the export. Missing records are not automatically
labelled unpaid rent. All amounts are integer EUR cents; the CSV is UTF-8, uses a
semicolon separator and French decimal commas, and escapes spreadsheet formulas
in user-provided text.

This first register supports full monthly payments. Partial payments, several
transfers split across different years, refunds, deposits, insurance/other income,
expenses, non-EUR currencies and accounting on an accrual basis are outside its
scope. Do not silently include those as full monthly rent. These limits apply
especially when preparing accounts under a real/accounting regime: the cash view
does not determine the taxable accounting result.

The additive tables `work_rental_income` and `work_rental_income_changes` remain
in Work's PostgreSQL database. All operations check current workspace membership,
mutations use the existing CSRF protection, and exports are `no-store`. No model
or bank API is called for these totals. CI verifies actual receipt-year boundaries,
charges inclusion, preview exclusion, document/payment deduplication, corrections,
archived rentals, membership and CSV injection protection. Validate the deployed
AWS version with synthetic records; do not modify real rental data for acceptance.
