# My Rentals: monthly rent receipts

Open **My Rentals → Rentals & receipts** while signed in. Membership in the
Rentals application is required; application API keys alone do not open these APIs.

1. Save the landlord's name and address once.
2. Save each apartment's label, address, tenant names, rent excluding charges,
   and monthly charges. All amounts are EUR, stored as integer cents.
3. Optionally add an example: text PDF, 1–5 pages, or UTF-8 text, up to 2 MB.
   The application saves extracted text, not the original PDF or its signature.
   The standard French wording already works without an example or any AI call.
4. **Prepare wording from example** explicitly sends that example to the selected
   provider through Core's governed `it` scope. Treat its output as a draft:
   review it for old personal data, dates and amounts, and save it yourself.
   Supported placeholders replace the relevant fields when rendering a receipt.
   Original PDF layout and signature images are not reproduced.
5. Each month choose the rental month, enter the actual payment date, and confirm
   full payment of rent plus charges. The current month defaults to Europe/Paris.
   A future payment date or unconfirmed full payment is rejected by the server.
6. Download a clearly marked preview or generate the receipt. Issuance saves the
   original PDF and its data snapshot. Download it again in **Saved receipts**.

No email is sent automatically and no bank connection verifies payment. The owner
is responsible for the payment declaration and reviewing the document. For French
residential rentals, a quittance distinguishes rent and charges and attests full
payment; a partial payment requires a receipt instead. Electronic transmission
requires the tenant's express agreement. See
[Service-Public](https://www.service-public.gouv.fr/particuliers/vosdroits/F1214)
and [Article 21](https://www.legifrance.gouv.fr/loda/article_lc/LEGIARTI000028806698).

## Privacy and storage

Records are keyed by Work's stable signed-in user UUID. Every read, edit, archive,
issue and download query checks that owner. Department membership grants access to
the feature, not to another member's rental data. Mutation endpoints require the
existing same-origin CSRF check. Responses and PDFs are `no-store`; personal data
is not placed in URLs or browser storage. The existing Work PostgreSQL role owns
three additive tables, initialized under the startup migration advisory lock:
`work_rental_profiles`, `work_rental_properties`, `work_rental_receipts`.

Rentals and receipt rendering belong to Work; model access remains in Core.
Monthly generation uses no LLM: the application fills in confirmed facts and
computes amounts deterministically. Saved PDFs do not change after a profile,
tenant, amount or template edit. Archiving retains issued receipts. A lock and
unique property/month constraint prevent duplicates; retrying returns the original.
A different payment date for an issued month is refused rather than silently
rewriting a financial document.

## First-version limits

French-language receipts, EUR, full monthly payments, up to 50 active rentals and
the latest 100 receipt entries. No partial payments, prorating, legal/payroll
calculation, electronic signature, correction/void workflow, OCR or automatic email.
Only extracted example text is retained. The model may suggest wording but cannot
edit records, verify payments or issue a receipt from a conversation. A future
agent must use the same authenticated and confirmed business actions.

CI covers database ownership, CSRF, explicit confirmation, variable payment dates,
leap-year periods, cents arithmetic, PDF text, immutable downloads, duplicate
prevention and model-draft isolation. Deploy reviewed images to AWS without
resetting the existing OIDC/PostgreSQL Helm values; verify actual startup and
review an AWS-rendered synthetic PDF before user acceptance.
