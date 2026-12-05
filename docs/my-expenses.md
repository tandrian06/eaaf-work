# My Expenses

Open **Home → My Expenses** (`/applications/expenses`) after signing in. The application is available to every signed-in Work user; no new Cognito group is required. Existing department permissions are unchanged.

## Record spending

Choose **Add an expense** and enter its actual date, positive EUR amount (up to two decimals), category, merchant and payer. Categories can be selected or typed. Add an optional note and one supporting PDF, PNG or JPEG up to 2 MB. Photos are normalized to JPEG with metadata removed (maximum 5 million pixels); PDFs are limited to 30 pages and must be readable and unencrypted. Files are downloaded as attachments, never embedded as executable page content. Ticket extraction is not connected.

The expense and its supporting file are saved atomically. Retrying the same create request does not duplicate it. **Edit** corrects a record with revision checking; a stale edit is rejected. Attach a replacement document or explicitly remove the old one. **Remove** excludes the expense from totals and deletes its file; an audit record of expense corrections remains.

## Monthly dashboard

Choose a month to see the total, category breakdown, amounts by payer and recorded expenses. Historical dates from 2000 onward are supported; future expenses are not. **Export CSV** downloads that month in EUR. Values that could be interpreted as spreadsheet formulas are escaped. This is a spending record, not accounting, a reimbursement settlement or a bank feed. My Employees and My Rentals do not automatically feed these totals.

## Share with a household or team

Every user starts with a private workspace. Under **Members & sharing**, its owner can rename it and invite a verified email. The invitation appears to that person after signing in; it does not send an email or create a Cognito account. It expires after seven days. The invited person clicks **Accept**, then selects the shared workspace. Members can read, add, correct and remove all expenses and documents there. Only the owner can manage sharing; removal is effective on the next request. This membership is independent of rentals and employees.

## Storage and deployment

The existing authenticated Work service and PostgreSQL database store separate `work_expense_*` tables plus `work_expenses`. Startup creates them additively under a migration lock; existing records in other applications are unchanged. Files are stored as BYTEA in the current database for this first version, covered by its backup/access policies. Limits: 10,000 active expenses, 100 MB of current documents per workspace, 25 members plus pending invitations. A later move to object storage can keep the API unchanged. No new AWS service or IAM permission is required.

All mutations use Work’s CSRF verification; actor identity comes from the signed-in session. Expense workspace selection is checked against membership for listing, export, records and downloads. Responses use no-store. Amounts use integer cents. No private file, real expense or invitation is committed to Git.

```mermaid
flowchart LR
  U[Signed-in user] --> W[My Expenses]
  W --> A[Work API: identity, CSRF, workspace membership]
  A --> D[(Existing Work PostgreSQL)]
  D --> E[Expenses and audit]
  D --> F[Private supporting documents]
  A --> M[Monthly dashboard and CSV]
```
