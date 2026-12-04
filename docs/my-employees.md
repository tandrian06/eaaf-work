# My Employees

Open `/applications/employees`. Existing `/applications/hr` APIs and conversation history remain compatible; the internal department and Cognito group stay `hr` / `work-hr`. No application keys or existing conversations are changed.

## First use

1. Open **My Employees → Employees → Add an employee**. Enter first name, last name, address, employment start date and a suggested or custom job type. New job types are retained in this workspace.
2. The employee opens in **Monthly summary**. Expand **Hourly rates & history** and save the initial hourly rate in EUR, explicitly selecting **Net** or **Gross**, with an effective date covering the first shift.
3. In **Attendance & summary**, set **Usual hours per day** (for example 8), then click **Save usual hours**. Select the presence days in the monthly calendar. Each newly selected date takes the usual duration; click **Hours** below a selected day to set an exception. Click **Save attendance** to save all selections atomically. Unchecking a recorded work day removes that day’s working time when saving.
4. Use **Absences, leave & detailed time entries** for absence/leave dates or optional start/end times. Enter kilometre allowances, fixed allowances or expenses separately.
5. Review the monthly totals and confirm the actual payment date only after payment. The application does not send money.

Same-day shifts only: split overnight shifts over two calendar dates. Clock minutes minus unpaid breaks are paid at the applicable rate and rounded to the nearest cent per entry. Overlapping shifts, duplicate shifts and attendance conflicting with an absence/leave date are rejected. This tracker does not calculate DST adjustments, overtime, statutory contributions, paid-leave entitlements, tax exemptions, gross/net conversion or payslips. Absence and leave record a whole date and add no remuneration. EUR is the only supported currency initially. The selected month is the **month worked**, not the month money was received.

## Rate history and corrections

New rates must take effect after previous rates and all recorded attendance. Gross or Net is freely selectable; no conversion is calculated. Each working-time entry stores the rate applicable to its date, its basis and calculated cents. A later rate increase does not recalculate past attendance. The hourly-rate editor opens the rate applicable to the selected month. You can correct its amount or Gross/Net basis, with a revision check and audit trail, or add a new effective date. A correction does not recalculate or relabel saved attendance. Only newly recorded or explicitly corrected working-time entries use the changed rate. If a month contains both bases, its Net and Gross remuneration totals are shown separately.

Identity, time and allowance corrections require the current revision; stale concurrent edits fail rather than overwrite another member's changes. Record deletions are soft removals and retain an audit trail. Archiving an employee keeps their records and summaries but prevents new entries. Archive is not a permanent personal-data deletion workflow.

Payment confirmation stores the monthly snapshot and its fingerprint. Changing/removing entries afterward marks that confirmation as out of date; reconciling and confirming the revised summary replaces it with an audited confirmation. Repeated confirmation of the same entries is rejected. Remuneration and allowances are displayed separately: no claim is made that their sum is an official net/gross salary.

## Shared household or team

Under **Members & sharing**, the workspace owner can rename the space, invite a verified email, revoke pending invitations or remove members. My Employees membership is **independent of My Rentals**: sharing rentals does not share salary or identity information. Each person still uses their own Cognito account and needs access to My Employees.

Invitations appear within My Employees when the recipient signs in with the matching verified email; they expire after seven days. No email or new sign-in account is created. All accepted members can read and modify employee records and see remuneration. Only the owner manages membership. Removing a member revokes workspace access on the next request. Conversations remain private and the conversational assistant cannot read or edit employee records.

## Storage and deployment

Work's existing PostgreSQL database stores `work_employee_workspaces`, `work_employee_members`, `work_employee_invites`, `work_employee_types`, `work_employees`, `work_employee_rates`, `work_employee_records`, `work_employee_payments` and `work_employee_audit`. Startup creates these tables under a migration advisory lock. No additional AWS service or IAM permission is required.

Every `/api/employees` endpoint requires a signed-in HR-authorized session. Workspace membership is checked on every read/write; the actor comes from that session, never a request body. Mutations use Work's existing CSRF protection. Workspace row locks serialize mutations and membership changes. Employee data stays server-side; the browser does not persist it in localStorage. Existing PostgreSQL backup/retention practices cover these tables too.

GitHub CI uses isolated PostgreSQL to verify access boundaries, rate history, rounding, conflicts, archive retention, sharing and payment staleness. Production acceptance uses synthetic users/records only, removed afterward. No local application tests are required for deployment validation.

## Data flow

```mermaid
flowchart LR
    U[Signed-in user] --> W[My Employees]
    W --> A[Work API: HR access and workspace membership]
    A --> E[Employee identity and job types]
    A --> R[Append-only hourly rates]
    A --> T[Attendance and allowance entries]
    E --> M[Monthly remuneration summary]
    R --> T
    T --> M
    M --> P[Payment confirmation snapshot]
    A --> DB[(Work PostgreSQL)]
    W -. Private conversations .-> C[EAAF Core Gateway]
```

Saved employee records are not sent to Core or a model provider. A user can still choose to type information into their private conversation; normal provider disclosure rules then apply.

## Presence calendar

The calendar uses Monday-first weeks and date-only values, including leap years, without converting dates through the browser timezone. Future dates and dates before employment are disabled. Absence and leave dates remain visible and cannot be marked present until the conflicting entry is removed. Archived employees are read-only in the calendar.

Usual daily hours are saved per employee, with a default of 8 hours initially. Changing this setting affects new selections only. Existing attendance and specific-day overrides retain their durations. Durations use whole minutes, up to 24 hours per date; for example, 7.5 hours means 7 h 30.

Selections are drafts until **Save attendance**. The footer shows selected presence days, total hours and whether there are unsaved changes. Navigating away from the month or leaving the page warns before discarding a draft. The save compares the monthly fingerprint to reject concurrent changes. It updates only changed working-time dates, preserves unchanged shift IDs, rates and amounts, and leaves allowances, absences and leave untouched. Changed working-time dates replace detailed shifts with one daily-duration entry; previous entries are soft-removed with an audit trail. The server applies the hourly rate effective on each selected date. A missing rate or conflicting absence rejects the whole update. Saved payment confirmations become out of date if working-time records change.

## Monthly expenses

**Record an allowance or expense → Applies to → Whole month** records a global amount for that employee and month, without inventing a day. Choose **Specific day** for a dated expense. Kilometre allowances, fixed allowances and reimbursements support either scope; monthly kilometre entries use the total distance for the month. Expense and fixed amounts use quantity 1.

Monthly expenses are included once in the selected month’s allowance total, not copied onto each presence day or shown as a day-specific calendar marker. Editing can move an expense between months or change it to a dated entry; revision checks prevent stale overwrites. Future months and periods before employment are rejected. Calendar saves preserve monthly expenses just like dated ones. Expense changes make a previous payment confirmation out of date.

### Apply a usual duration to existing presence days

After changing **Usual hours per day**, click **Apply to selected days** to replace the durations of every currently selected presence day in the displayed month, including day-specific exceptions. A confirmation shows the duration, selected-day count and month. The calendar footer updates immediately and marks the change as unsaved. Click **Save attendance** to update recorded hours and remuneration. Saving the usual-hours preference alone continues to leave recorded days unchanged. Unselected dates, absence/leave dates and allowances are unaffected. **Discard changes / reload** cancels the draft; the existing monthly fingerprint check still prevents overwriting another member's changes.
