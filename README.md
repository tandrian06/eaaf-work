# EAAF Everyday

## Home and applications

The Home page (`/`) presents My assistant separately from My applications: My Employees,
My Rentals, My Groceries, My Expenses and My Tasks. Visibility follows the signed-in user's permissions.
Application URLs are `/applications/general`,
`/applications/employees`, `/applications/rentals` and `/applications/groceries`. Each application
includes conversations and private saved history; more capabilities can be added
to the application later. Settings contains assistant selection and optional search
choices. The interface does not expose Gateway administration to signed-in users.

Existing `/chat/...` page links redirect to their application equivalent, preserving
conversation links. General App continues to use the internal `global` department,
so this rename does not move or reset existing conversations. Existing Core API
paths and old Work API endpoints remain compatible.

My Rentals now includes private rental records and monthly PDF rent receipts:
save the landlord, apartments, tenants and amounts once, then confirm full payment
and enter its actual date each month. An optional example helps draft reusable
wording; every generated receipt is saved in its workspace. Household or team
members can share a workspace through accepted invitations, while keeping their
own sign-in accounts and private conversations. Existing rental records are
preserved and remain personal until the owner shares access. See the
[rental receipt guide](docs/rental-receipts.md).
The [template library and personal profile guide](docs/receipt-templates-profile.md)
covers ready-to-use wording, reviewed template proposals, blank signature areas,
private imported/drawn signatures and apartment-aware PDF filenames.
[The rental dashboard and gross-income guide](docs/rental-income.md) explains the
annual recorded-payment summary, historical entry and CSV export for preparation
without calculating taxes. My Groceries offers a [quick shared shopping list](docs/my-groceries.md): add a product, mark it bought and put it back on the list when needed. Conversations and sample reference documents remain available. My Employees saves employee identities,
custom job types, immutable hourly-rate history, attendance and allowances in separate
shared workspaces. Its monthly remuneration tracker records payment confirmations,
not payslips, statutory contributions or automatic leave remuneration. See the
[My Employees guide](docs/my-employees.md). Price APIs and further business actions are future
increments. Legacy `it`/`marketing` database, Core and Cognito identifiers are retained
to preserve existing keys, access and private history; the new applications use
those same isolated scopes. New reference corpora replace the old VPN/brand samples.

EAAF Everyday is EAAF’s personal and family portal, bringing together the assistant and everyday applications. The repository and deployment retain the technical name EAAF Work. The portal connects to the [EAAF Core Gateway](https://github.com/tandrian06/eaaf) over HTTP.

The [installable Everyday web app](docs/everyday-pwa.md) supports mobile and
desktop browsers with the same account and data as the portal.

For Kubernetes, use the [independent Work Helm chart](docs/helm-deployment.md).
Core is deployed separately; the chart references its API and optional private CA.

Optional [user authentication with standard OIDC](docs/user-authentication.md)
adds server-side sessions, department groups and private saved conversations.
The AWS deployment uses Cognito and PostgreSQL. Signed-in users can reopen their
conversations after reloading or signing in again; RAG sources remain attached to
their replies. The default local application-key demo remains in-memory.

## Run locally

Start EAAF Core with the scoped authorization and embeddings endpoints using its Docker Compose instructions. From this repository in PowerShell with Python 3.14:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn eaaf_work.app:app --host 127.0.0.1 --port 8001
```

Open [EAAF Everyday](http://127.0.0.1:8001/) and enter the application key for the selected space from Core's local `.env`. Work uses `http://127.0.0.1:8000` by default. Set `EAAF_GATEWAY_URL` before starting Work to use another Gateway.

## Department search

Choose HR, enter the HR application key, enable **Use department knowledge**, and ask **Comment poser des congés ?**. The answer includes the source `hr-leave`. IT and Marketing have their own fictional corpora. Global offers chat.

Work loads the Markdown files listed in `config/knowledge.yaml`. To add a source, place a short UTF-8 Markdown file in the matching `knowledge/` directory, register a title and keywords in the manifest, and restart Work.

Keyword search runs locally. Semantic search is available when Core enables the OpenAI overlay and permits the embedding alias for the department. Work holds the document vectors in memory and sends embedding batches through Core. Each batch and each generation counts as its own governed request. Use synthetic inputs with external providers.

## Try Claude in HR

Enable Anthropic in [EAAF Core](https://github.com/tandrian06/eaaf#optional-anthropic-mode). In the HR space, enter the HR application key and select `eaaf-claude-haiku`. Enable **Use department knowledge**, choose keyword search, and ask **Comment poser des congés ?**. Work retrieves the `hr-leave` source locally and sends the selected excerpt through Core and LiteLLM to Anthropic. Work asks Claude to reply in French. The Sources panel shows the original English excerpt.

With both providers enabled in Core, select `eaaf-openai-mini` to compare generation using the same documents. Semantic retrieval continues to use OpenAI embeddings.

## Architecture

```mermaid
flowchart LR
    Browser["Browser"] --> Portal
    subgraph Work["AI for Work"]
        Portal["Applications and conversations"] --> RAG["Department RAG"]
        Portal --> Rentals["My Rentals · receipts and gross income"]
        Rentals --> PrivateDB["Member-scoped rental workspaces · PostgreSQL"]
    end
    subgraph Core["EAAF Core"]
        Gateway["Gateway · authentication and policies"] --> Router["LiteLLM Proxy"]
    end
    Portal -->|"Check key, department, and model"| Gateway
    RAG -->|"Generation and optional embeddings"| Gateway
    Rentals -.->|"Optional example-to-wording draft"| Gateway
    Router --> Mock["Local mock"]
    Router -.-> OpenAI["OpenAI · generation and embeddings"]
    Router -.-> Claude["Anthropic · Claude generation"]
```

Work asks Core to authorize the application key, department, and selected model before searching a corpus. Work forwards the same credential for generation and optional embeddings. Core applies usage limits and audit to those model calls. The browser holds the key in page memory.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

## Standalone container

Build and start Work with the Core URL reachable from the Work container.

~~~powershell
$env:EAAF_GATEWAY_URL = 'https://YOUR_CORE_ENDPOINT'
docker compose up --build --wait
~~~

Open http://127.0.0.1:8001/chat/hr. Enter the HR application key issued by
the selected Core deployment. Work forwards that credential for the scoped
authorization and completion calls. Keep provider credentials and the
LiteLLM master key on Core.

Work's Compose project has its own lifecycle and contains only Work.
It packages the department corpus and exposes the frontend on host loopback.
The process health endpoint is /healthz. It reports Work availability.
Verify /chat/hr/options and an authenticated completion to check the Core
connection. Core connection failures are reported as 502 and timeouts as 504.

For local Docker Desktop testing, a host API may be reachable through
http://host.docker.internal:8000. Verify connectivity with the host API's
actual binding. An address using 127.0.0.1 from inside Work refers to the
Work container. In AWS, configure Core's private service endpoint.

Changing EAAF_GATEWAY_URL requires recreating Work. Changes to the packaged
corpus require rebuilding the Work image. The browser holds the application
key in memory. The remote Core determines available models and enforces its
own policies, quotas and audit.

For a private Core certificate, mount its public PEM certificate into Work
and set EAAF_GATEWAY_CA_FILE to that path inside the container. Work checks
the certificate chain and the hostname or IP in EAAF_GATEWAY_URL.
The certificate's private key stays on Core. A missing or invalid CA file
fails Work startup. Certificate replacement requires redistributing the
public certificate and recreating Work.

## My Expenses

[My Expenses](docs/my-expenses.md) records EUR expenses with date, category, merchant, payer and an optional PDF/photo. A monthly dashboard and CSV export summarize recorded spending. Each user starts with a private expense workspace and can invite verified-email members independently of rentals or employees. This first version uses manual entry; it does not read tickets with AI or import other applications’ payments.

## My Tasks

[My Tasks](docs/my-tasks.md) is a personal/shared to-do list available across applications: quick capture, Done/Reopen, optional due dates and application links. It has independent membership and server-side persistence. Dates do not trigger notifications or business actions.

Home groups compact application cards under **Everyday** (Tasks, Groceries, Expenses) and **Management** (Rentals, Employees), while My assistant stays separate. The same groups appear in the sidebar and preserve each application’s permissions.

## Home overview

The [Home dashboard](docs/home-dashboard.md) shows tasks due today/this week, overdue and undated tasks, plus recorded grocery, expense, rental and employee indicators. It includes all authorized personal/shared spaces and identifies each space. Done actions and space links reuse existing authorization; the overview is read-only and makes no AI calls. Compact Everyday/Management application cards remain below it.

The [personal and family assistant persona](docs/personal-family-assistant.md) guides My assistant’s welcome suggestions and server-side role: everyday organization across personal and household needs. Saved-data access and app actions are not enabled merely by this persona.

Interface languages: [EN / FR selection and current coverage](docs/languages.md).
