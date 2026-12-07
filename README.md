# Customer Retention & Churn Analytics Platform

A full-stack customer retention application that turns churn predictions into reviewable, evidence-backed follow-up workflows. Import customer data, score churn risk with the bundled XGBoost model, investigate individual customers using model explanations and operational evidence, and prepare retention actions for human approval. The React workspace provides portfolio, import, investigation, action-center, and reporting screens; the FastAPI service exposes the corresponding API, backed by PostgreSQL.

## Application features

- **Customer data imports:** Upload CSV or Excel workbooks, map source columns, preview validation results, and identify invalid rows before scoring.
- **Churn scoring and portfolio:** Run durable background scoring jobs, browse the latest customer risk scores, filter by churn/stay classification, and review prediction history.
- **Evidence-backed investigations:** Ingest support, billing, usage, and feedback evidence; review signed TreeSHAP feature contributions alongside cited records. Investigations distinguish supported hypotheses from insufficient evidence.
- **Retention planning and controls:** Generate policy-based action proposals linked to evidence. Separate operator and approver roles, consent references for sensitive actions, audit decisions, and execute internal follow-up tasks. External actions are simulations, not live customer contact or account changes.
- **Outcome tracking and reports:** Record action resolution and observed customer outcomes, and review portfolio classifications and recorded outcomes. Incremental retention impact is not currently measured.
- **Tenant-aware API and operations:** Authenticate with bearer tokens and role checks, scope records by tenant, process retryable idempotent jobs, and run migrations through Alembic.
- **Optional local voice workflow:** Support an opt-in English browser conversation with local transcription, response generation, and speech synthesis. Operators review and select grounded feedback before it is saved. See [Local voice setup](VOICE_SETUP.md).

**Technology:** Python, FastAPI, XGBoost, scikit-learn, PostgreSQL, SQLAlchemy, Alembic, React, TypeScript, Playwright, and Docker Compose.

The bundled model's documented frozen holdout results are **0.837 ROC-AUC**, **0.667 average precision**, and **0.620 F1**. These are historical offline evaluation metrics, not production or measured retention results.

## Start locally

Requires Python 3.12 and Docker Compose. Run these commands from the workspace root in PowerShell or a portable shell.

```sh
python scripts/init_dev.py
docker compose up --build
```

Keep the two bearer tokens printed by the setup script. It generates a random PostgreSQL password and stores only bearer-token hashes in the ignored `.env`. The API waits for PostgreSQL and runs `alembic upgrade head` at startup. Open http://localhost:8000/docs for OpenAPI and interactive calls.

To use an existing PostgreSQL database from PowerShell, set `DATABASE_URL` to its SQLAlchemy connection URL, and set `CHURN_API_KEYS` to the JSON value in `.env`. Use a dedicated database for this application.

```powershell
python -m venv .venv-backend
.venv-backend/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv-backend/Scripts/python.exe -m alembic upgrade head
.venv-backend/Scripts/python.exe -m uvicorn backend.main:app --host 127.0.0.1
```

On Unix, use `.venv-backend/bin/python`. The existing workspace `.venv` may point to a different Python installation. Generate a fresh environment with Python 3.12.

## Example workflow

### React workspace

For the optional browser microphone and local English voice assistant, see [Local voice setup](VOICE_SETUP.md).

With the backend running, install and start the frontend with Node.js 22.12+ (or Node.js 20.19+).

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

Open http://127.0.0.1:5173. Use **Settings** to enter your operator and approver tokens for this browser tab. The development server forwards API requests to http://127.0.0.1:8000. Set `BACKEND_URL` in `frontend/.env.local` to change the proxy target. For a separate production API origin, set `VITE_API_BASE_URL` before building and configure the backend's allowed frontend origin.

The frontend lives in `frontend/src`. The API client and response types are in `api.ts`, and feature files cover the portfolio, imports, customer investigations and actions, and reports.

```powershell
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend test
```

Browser tests use Microsoft Edge and start the real FastAPI backend with a temporary SQLite test database. Run them with the Python backend dependencies installed and ports 5174 and 58091 available. See [Frontend API contract](frontend/API_CONTRACT.md) for supported workflows and API limits.

### Command-line requests

In PowerShell use `curl.exe` for the commands below and create `$TOKEN` with the generated operator token. In a portable shell use `curl` and set `TOKEN` equivalently. Replace the ID placeholders with IDs returned by prior calls.

```sh
curl -H "Authorization: Bearer $TOKEN" -F "file=@examples/customers.csv" http://localhost:8000/api/v1/datasets/upload
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: demo-score-1" http://localhost:8000/api/v1/datasets/DATASET_ID/score
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/jobs/JOB_ID
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/v1/customers?sort=-risk"
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: demo-investigate-1" http://localhost:8000/api/v1/customers/CUSTOMER_ID/investigations
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/jobs/INVESTIGATION_JOB_ID
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/investigations/INVESTIGATION_ID
curl -X POST -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/investigations/INVESTIGATION_ID/retention-plan
curl -X POST -H "Authorization: Bearer $APPROVER_TOKEN" http://localhost:8000/api/v1/actions/ACTION_ID/approve
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: demo-execute-1" http://localhost:8000/api/v1/actions/ACTION_ID/execute
```

The fixture upload reports three valid rows and one unknown category. The job reaches `partial_completed`.

```json
{
  "status": "partial_completed",
  "attempts": 1,
  "result": {
    "total": 4,
    "scored": 3,
    "invalid": 1,
    "errors": [{"row": 5, "customerID": "CUST-INVALID", "reason": "Unknown category in Contract"}]
  }
}
```

Upload `examples/evidence.csv` as multipart `file` to `/api/v1/evidence/upload` after scoring the customers. These are synthetic fixtures. Update their timestamps when exercising the example beyond the investigation's 180-day window. Start a new investigation with a new key to include recently ingested evidence. Each hypothesis includes the persisted evidence IDs. Without evidence the report contains `insufficient_evidence` and still shows signed TreeSHAP model indicators in log-odds.

## Routes

All paths in the table are relative to `/api/v1`. Legacy `POST /predict`, `GET /`, `GET /health`, and `GET /ready` are public. `/ready` checks the deployed model and migrated DB connectivity.

| Method | Path | Result or body |
| --- | --- | --- |
| GET | /model/info | Model digest, ordered features, fitted categories and threshold |
| POST | /datasets/upload | Multipart CSV/XLSX, 201 with validation or suggested mapping |
| POST | /datasets/{id}/map | JSON map from target feature names to source headers, plus `customerID` |
| POST | /datasets/{id}/score | 202 with durable job, requires Idempotency-Key |
| GET | /jobs/{id} | Job state, attempts, and final row counts and errors |
| GET | /jobs/{id}/predictions | Paginated row-ordered results, `format=csv` available |
| GET | /customers | Latest predictions, `prediction=churn\|stay`, `sort=-risk\|risk` |
| GET | /customers/{id} | Profile snapshot, latest risk, evidence count, investigation and plan/action references |
| GET | /customers/{id}/predictions | Paginated prediction history |
| POST | /evidence/upload | Multipart CSV/XLSX with source IDs, category, timezone-aware timestamp and description |
| POST | /customers/{id}/investigations | 202, optional `prediction_id` and `sources`, requires Idempotency-Key |
| POST | /investigations/bulk | 202, `customer_ids` of up to 20 selected customers and optional `sources`, requires Idempotency-Key |
| GET | /investigations/{id} | Evidence, qualified hypotheses and TreeSHAP |
| POST | /investigations/{id}/retention-plan | 201 with proposals, optional `revise` and `requested_action` |
| GET | /plans/{id} | Plan revision, policy and actions |
| POST | /actions/{id}/approve | Approver only, records a `consent_reference` for external actions |
| POST | /actions/{id}/reject | Approver only, records terminal rejection |
| POST | /actions/{id}/execute | Creates one internal task or mock result, requires Idempotency-Key |
| GET | /actions/{id} | Approval, execution, audit, task and outcome history |
| POST | /actions/{id}/outcomes | 201, accepts `resolution`, optional `observed_churn`, `response` and `notes` |
| GET | /tasks | Paginated open follow-ups, optional `due_only=true` |
| GET | /analytics/overview | Latest prediction counts, recorded outcome counts, and null incremental retention |

List queries with pagination accept `limit` and `offset`. Unauthenticated calls return 401, forbidden roles return 403, and out-of-tenant records return 404. A conflicting operation returns 409, oversized requests return 413, and malformed or invalid requests return 422. Correlate requests using the `X-Request-ID` response header and background work using the returned job ID.

## Data and execution

- Uploads retain the original bytes in PostgreSQL, with tenant-scoped content deduplication. The first valid row for a customer within a file wins. Other valid uploads can create new snapshots for the same business key. Blank TotalCharges uses the original imputer. Unknown categories are reported against the fitted encoder's categories. Extra columns, including historical Churn, are excluded from inference.
- The PostgreSQL-backed worker claims jobs with row locks and skips locked work. Processing is bounded by file and row limits, with inference in chunks of 256. The process running the job reports live in-memory progress. Final counts and customer history commit together in PostgreSQL. Other API processes can see queued until that commit. Failed work rolls back before retrying, up to three attempts. A process crash releases the lock and makes the job available again. Start with one Uvicorn process for local development.
- Tenant identity and roles come from a deployment-provisioned map of bearer token SHA-256 digests. Supported roles are viewer, operator, approver and admin. Tenant and customer keys constrain DB references. Rotate keys by replacing the deployment configuration. Dev auth requires an identity provider or managed key provisioning for production operations.
- Internal actions create durable follow-up tasks. Customer contact and financial actions require a tenant action allow-list in `CHURN_TENANT_ACTIONS`, approver authorization and an operator-supplied consent reference. The mock records `dry_run` only. Live consent verification, financial limits and service integrations are deployment work before enabling real actions.
- Configurable `CHURN_LLM_PROVIDER=http` requires `CHURN_LLM_URL`, `CHURN_LLM_TOKEN`, and `CHURN_LLM_MODEL`. The endpoint accepts a model, instruction, options with temporary IDs and structured output schema, and returns `{"evidence_ids": ["0", ...]}` in priority order. It receives category metadata without descriptions or customer identifiers. Invalid output, timeouts and missing credentials use deterministic ordering. Grounded text is generated from validated evidence categories. Supported categories are defined in `backend/investigation.py`.
- For a deployment beyond local development, configure TLS, DB storage encryption and backup, credential rotation, access and retention policy, and per-credential rate limiting at the ingress. `MAX_UPLOAD_BYTES` and `MAX_UPLOAD_ROWS` default to 5,000,000 and 10,000. The model path is a trusted deployment setting, `CHURN_MODEL_PATH`.

## Verify and maintain

```sh
python -m pytest -q -p no:asyncio
```

By default, tests migrate isolated SQLite databases in explicit test mode. Set `CHURN_TEST_POSTGRES_URL` to a disposable PostgreSQL database to use PostgreSQL for the same suite. It creates and removes one temporary schema per test. Use `python -m alembic current` to inspect the applied revision.

```text
backend/
  main.py, schemas.py          FastAPI and legacy predict contract
  ml.py                        Original pipeline and grouped TreeSHAP
  api.py, ingestion.py         Dataset, prediction and customer operations
  security.py, repository.py   Authentication and tenant-scoped transactions
  db.py, migrations/           Schema and Alembic revisions
  jobs.py                      Durable retrying worker
  investigation.py            Evidence ingestion and investigation agent
  retention.py                Policy, planning, approvals, execution and monitoring
examples/                      CSV, XLSX and synthetic evidence fixtures
tests/                         API and model acceptance tests
```

The frozen holdout contained 1,057 customers. Historical results were accuracy 0.7843, precision 0.5831, recall 0.6619, F1 0.6200, ROC-AUC 0.8371 and average precision 0.6669. The known prediction fixture gives 0.79128236 before the legacy endpoint rounds to 0.7913, with churn class 1 at threshold 0.37. These metrics describe the historical holdout.

The original training and experiment scripts, source dataset, and generated reports are in `learn ml/`. Run those scripts from inside that folder so their relative data paths resolve. The deployed model is at `models/churn_candidate.pkl`.
