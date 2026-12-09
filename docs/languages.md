# Interface languages

Home, My assistant and application pages offer an **EN / FR** selector, stored in this browser as
`eaaf-work-language`. English is the default. Blocked storage still allows
switching for the current page. No cloud resource or account permission is added.

The catalogue covers navigation, dashboard labels, Tasks, Groceries, Expenses,
Rentals, Employees and profile form labels, authored help text and primary actions.
Authenticated panels loaded after page initialization use explicit translation
markers. No user-supplied record text is automatically translated. Secondary
server error messages and some generated summaries remain in English; Cognito
sign-in pages have their own localization settings. The UI catalogue is extended
without modifying API field names, URLs, saved values or PDF receipt wording.


The preference changes presentation only. It never translates or modifies saved
task titles, workspace names, rental/employee records, conversations, or an unsent
draft. Application URLs remain stable. Suggestions only fill the composer; they
do not submit a request or save a task. The assistant follows the language of the
latest user message, so a French suggestion naturally starts a French exchange.

Translations use an explicit UI catalogue and marked source elements. User data
is never traversed for automatic string replacement, and no translation-provider
request or additional model call is made. GitHub CI browser checks cover desktop
and mobile, persistence across navigation/reload, dashboard labels, suggestions
and preservation of an unsent draft.
