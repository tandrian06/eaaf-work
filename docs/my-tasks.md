# My Tasks

**Home → My Tasks** (`/applications/tasks`) is available to every signed-in Work user, independently of department applications. Navigation from the application pages also links here.

## Capture and complete

Type a title and choose **Add** or press Enter. The create form directly shows optional **Related application** and **Due date** fields. No application link is needed for a personal task. **Done** moves it to the collapsed completed section; **Reopen** returns it to To do. **Edit** changes the title, date or application without changing its completion state. **Remove** asks for confirmation.

Due tasks sort before undated tasks; overdue open tasks are labelled. Dates use the Work calendar date in Europe/Paris. There are no scheduled reminders or notifications yet. Related applications are navigation links, not automatic workflows: a task does not send a receipt, submit leave or change another application’s records. Links do not grant application access.

Repeated create requests use an idempotency key and cannot duplicate a task or undo a later completion/edit. Separate deliberate tasks can have the same title. Corrections and completion changes require the latest revision. This first version needs a network connection; a failed add keeps the input for retry.

## Personal and shared lists

Every user starts with a private **My tasks** workspace, selected by default. Under **Members & sharing**, its owner can rename the space and invite a verified email. After signing in, the recipient accepts the invitation and selects the shared workspace. The invitation expires after seven days; no email or Cognito account is created. Members can see, add, edit and remove all tasks there; only the owner manages sharing. Membership is independent of rentals, employees, expenses and groceries. To keep personal tasks private, keep them in a space you have not shared. The current version supports one owned space per user plus spaces shared with them.

Lists refresh when returning to the app and every 20 seconds while visible and not editing; **Refresh** is available. Signing out clears access; records stay on the server.

## Storage and deployment

Additive PostgreSQL tables `work_task_workspaces`, `work_task_members`, `work_task_invites`, `work_tasks` and `work_task_audit` use the existing Work database. Startup migrations use locks; other app records remain unchanged. The shared-workspace component is reused with a separate, fixed task namespace. Limits: 5,000 active tasks and 25 members plus pending invitations per space.

All list/record APIs check signed-in membership; mutations require CSRF verification. Responses use no-store. No new cloud resources, application keys or Cognito groups are required. No AI provider is called for task CRUD. Tests run on GitHub CI (real PostgreSQL and desktop/mobile Chromium) and AWS with synthetic records removed afterwards.

```mermaid
flowchart LR
 U[Signed-in user] --> T[My Tasks]
 T --> A[Work API: identity and workspace permissions]
 A --> P[(Existing PostgreSQL)]
 T -->|Optional navigation| C[Employees / Rentals / Groceries / Expenses]
```

## Application catalogue

Home and application navigation separate **Everyday** (My Tasks, My Groceries, My Expenses) from **Management** (My Rentals, My Employees). My assistant stays separate. Home uses compact cards with an icon, title and short description; empty groups are hidden according to the existing application permissions. Grouping does not change access or sharing.

## Add a product from a task

For a task associated with **My Groceries**, users with access to that application see **Add to shopping list**. Review the suggested product name, select a shopping workspace you belong to, then **Add product**. French/English buying prefixes are removed conservatively; the name remains editable. This calls the existing authenticated Groceries API with its own membership and CSRF checks. It does not grant shopping access from task membership.

The product is actually saved; the success link opens the selected shopping workspace. Existing pending products are not duplicated and network retries use the same request ID. The task is marked Done manually once the shopping is finished. The ordinary My Groceries link remains navigation only; merely selecting a related application does not create a product. No automatic two-way synchronization is added.

## Automatic shopping creation (current behavior)

Choosing **Related application → My Groceries** now shows a product suggestion and a shopping-workspace selector directly in the task form. **Add** saves the task and product in one PostgreSQL transaction. If either operation fails (including missing shopping membership), neither is saved. The existing My Groceries app permission is required in addition to task access. Other related applications remain navigation links only.

Editing a task to link My Groceries also creates the product. Existing linked tasks are not migrated automatically: use **Edit → Save task**, review the target list, and save. The task’s My Groceries link opens that selected shopping workspace. Saving an existing link again does not duplicate the product or reset its Bought state. Changing the product or target list creates a new shopping entry; old entries are retained. Completing/removing a task does not automatically mark a product bought or remove it.

The earlier manual Add to shopping list action is retained only for old tasks without a saved shopping association. Task and grocery records share a transaction through the grocery service’s transaction-aware write. There are no new tables or cloud resources. Existing records stay unchanged until a user saves them.
