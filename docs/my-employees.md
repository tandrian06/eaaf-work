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

## Day, Week and Month views

Use **View** to switch between **Day**, **Week** and **Month**. In Day/Week, choose a date in the calendar on the left; the second column shows **Present**, **Hours worked** and **Kilometres travelled** for that day. On smaller screens the detail panel follows the calendar. Month retains the existing multi-day selection workflow.

Save the employee's **Mileage rate · EUR/km** once alongside **Usual hours per day**, using **Save employee defaults**. Daily entry asks only for distance; reimbursement uses that saved rate. A rate of 0 records distance without a reimbursement. Existing mileage snapshots keep their recorded rate when the employee default changes. Correcting a day's distance uses the current default. Identity edits from older clients preserve this preference.

**Apply day changes** stages the selected day's hours and mileage. **Save attendance** persists all current-month draft changes atomically, guarded by both the monthly fingerprint and employee-default revision. Clearing presence removes working time only; set distance to 0 separately to remove that day's mileage. Other days, non-mileage expenses, monthly allowances and absence/leave records are preserved. Removing an absence is required before marking its date present; mileage can be entered independently of presence. Multiple mileage rates on one day require editing those expense entries individually rather than overwriting them in the day panel. Monthly mileage is displayed as a warning because it is additional to dated journeys, never allocated automatically across days.

The arrows follow the selected view (one day, one week or one month). Weeks start Monday and include adjacent-month dates with read-only saved totals; open such a date to switch the active editing month. Switching months warns before discarding a draft. Changing only the view keeps the entire monthly selection, including hidden days. The footer and bulk Apply button always refer to the **whole selected month**, while the period note shows only displayed-day/week hours and dated kilometres. Future/pre-employment dates and archived employees remain read-only.

## Browser version consistency

Work pages include a content hash in each script/style URL so a browser cannot combine a freshly loaded employee panel with an older cached calendar controller. Static asset responses also use `Cache-Control: no-store`. Reloading the page after a deployment loads the matching interface version without manually clearing the browser cache.

GitHub CI additionally opens the actual Work page in Chromium with synthetic PostgreSQL data, clicks Month → Day → Week → Month at desktop and mobile widths, and saves daily mileage while checking that hidden monthly selections are retained. The model-discovery response alone is stubbed; employee APIs and database operations are real. Browser tests are enabled only in GitHub CI, not run on the workstation.

## Usual kilometres per day

Employee defaults now include **Usual kilometres per day**, separately from **Mileage rate · EUR/km**. Save them once with **Save employee defaults**. Selecting a new presence day in Month view stages that distance automatically; cancelling that new selection also removes its automatic mileage draft. In Day/Week, checking Present on a new date proposes the usual distance, which can be overridden before applying the day changes. Saved days and existing mileage are not filled or recalculated by changing this preference.

Use **Apply km to selected days** to explicitly replace mileage exceptions for the currently selected presence dates in the month. Its confirmation shows the distance and day count; **Save attendance** remains the persistence step. This does not change monthly mileage allowances or unselected dates. Days with different existing mileage rates must be edited individually. Automatically suggested distances and explicit manual mileage drafts remain distinguishable so cancelling a new presence selection does not silently delete a manually entered journey.

## Week template and daily corrections

Under **Week template**, configure hours and kilometres separately for Monday through Sunday, then **Save week template**. Each employee has their own rules. A saved rule immediately prefills an unrecorded date according to its weekday, including dates viewed in Day/Week. A zero-hour rule indicates no usual working hours; an actual exception can still be entered in Day view. The template creates no presence, payment or future attendance records. Specific weekday rules take precedence over the general usual-hours/kilometres settings.

The day panel now uses **Save this day**, which records or corrects only the displayed date's presence, hours and kilometres. Saved attendance retains its actual values when a template changes; correct that date explicitly to change them. Daily corrections keep an audit trail and invalidate a previous payment confirmation when the recorded facts change. Other dates and monthly allowances are untouched. Pending Month-view selections on other dates remain drafts after a daily save, with a rebased fingerprint; **Save attendance** still handles those optional bulk drafts.

### One-click Month attendance

In Month view, clicking a date records its presence immediately using that weekday’s saved hours and kilometres; no per-day Save button is needed there. Clicking again removes its working time and mileage tagged as automatically associated with that presence. Explicit manual journeys and unrelated expenses are retained. The date-scoped transaction preserves other recorded dates and pending bulk drafts. Day/Week retain **Save this day** for explicit corrections. Bulk Apply actions still create a draft with **Save attendance**, shown only when such a draft exists. Future/pre-employment dates remain unavailable for actual attendance.

### Correct directly in a calendar square

In Month view, use **Edit** below a date to change its hours and kilometres in place, then **Save**. **Cancel** or Escape leaves the recorded values unchanged. The ordinary day click still records/removes presence immediately. Day and Week retain their daily correction form. Saving a correction changes only that date, not the week template or other dates.

Daily mileage is shown in the calendar rather than duplicated in the allowance list. **Other expenses & special allowances** is collapsed by default and retains expense reimbursements, fixed allowances, monthly mileage and legacy daily entries with mixed rates. Existing records and audit history are preserved.
