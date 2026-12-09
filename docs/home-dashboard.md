# Home dashboard

Home now prioritizes what needs attention before the compact app catalogue. It uses recorded facts, without an AI-provider call, a bank connection or a scheduled background job.

## Tasks and periods

**Today** displays open tasks due today and overdue tasks. **This week** includes open tasks due through the current Sunday plus overdue tasks. Counts distinguish tasks due today, due Monday–Sunday, overdue, and undated. Dates use Europe/Paris. Completed and removed tasks are excluded. The initial scope is **all task spaces you belong to**, with the space name shown on every row; use the selector to choose one.

The view shows up to eight due/overdue tasks (current/upcoming dates first, then recent overdue tasks) and three undated tasks in a collapsible section. Counts cover the full selected scope, not only the preview. **Done** uses the existing revision-checked Tasks API with the row’s workspace; **Open My Tasks** opens the full list. Completing a task does not mark its associated grocery product Bought.

## Application overview

- **My Groceries**: active products not marked Bought.
- **My Expenses**: recorded EUR spending in the current calendar month.
- **My Rentals**: active properties and recorded rental payments without a receipt (active property, no linked or saved receipt for that rental period). This does not infer a payment, debt or legal obligation to issue a receipt.
- **My Employees**: active employees and working minutes actually recorded this month, including time previously recorded for archived employees. No salary or gross/net conversion is consolidated.

Each card combines all spaces the user belongs to and lists each space separately. Clicking a space opens that exact application/workspace; expenses and employee links carry the displayed month. Existing app permissions apply as well as membership: even an administrator cannot see a workspace they have not joined. Other applications’ payments are not added into the Expenses amount; there is no cross-application financial consolidation.

## Freshness and privacy

Use **Refresh overview** to reload; returning to the visible page rechecks sign-in and refreshes the overview. No localStorage is used. Responses are no-store, data is cleared on sign-out/account revalidation, and older fetches cannot overwrite a more recent filter selection. Unavailable data shows an error rather than invented totals.

`GET /api/dashboard` reads existing tables in one repeatable-read, read-only transaction. It creates no personal workspace, task, payment or receipt. Workspace identifiers in query parameters and application deep links are checked against membership. There are no new database tables, infrastructure resources, IAM policies or provider credentials.

## Product direction

The dashboard is a first action-oriented, mobile-friendly overview for personal and shared everyday administration. A future household model, recurring-expense forecasting, Calendar and contextual assistant actions can extend it. Those capabilities are not presented as already available. This version’s data access is deterministic; it does not transmit the overview or documents to an AI model.
