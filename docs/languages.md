# Interface languages

Home and My assistant offer an **EN / FR** selector, stored in this browser as
`eaaf-work-language`. English is the default. Blocked storage still allows
switching for the current page. No cloud resource or account permission is added.

This first translation covers Home navigation, application names and descriptions,
the dashboard's recorded-data overview, and the personal/family assistant welcome,
suggestions and main controls. Detailed application forms and secondary chat
controls still use English and will be translated progressively. This is not yet
a complete French translation of all applications or Cognito sign-in screens.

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
