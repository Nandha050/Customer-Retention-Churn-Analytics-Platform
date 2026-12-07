# Frontend API contract

The client uses the FastAPI implementation in `backend/`. Resource IDs are opaque UUID strings. The customer ID in URLs is the backend UUID; `external_id` is the display/customer lookup value. All versioned requests use bearer auth. Operator credentials authorize scoring and execution. Approver credentials authorize approve and reject requests, subject to backend policy.

| Endpoint | Request and fields consumed |
| --- | --- |
| GET /ready | Public database and model readiness |
| POST /api/v1/voice/sessions | Operator/admin only; optional local API returns a short-lived LiveKit room token, WebSocket URL, and assistant identity |
| POST /api/v1/voice/feedback | Operator/admin only; takes bounded speaker transcript turns and returns verbatim price/service feedback candidates for review |
| GET /api/v1/model/info | Model name, artifact version, features, categories, decision threshold |
| POST /api/v1/datasets/upload | Multipart file, returns dataset ID, headers, suggested mapping, valid/invalid totals, row errors and up to five preview rows |
| POST /api/v1/datasets/{id}/map | Object keyed by required field with uploaded header values; returns validation preview |
| POST /api/v1/datasets/{id}/score | Idempotency-Key, returns job |
| GET /api/v1/jobs/{id} | Status, optional live progress, result totals/errors or investigation ID |
| GET /api/v1/jobs/{id}/predictions | Offset/limit with format=csv for authenticated export |
| GET /api/v1/customers | Offset/limit, prediction=churn or stay, sort=risk or -risk; latest predictions |
| GET /api/v1/customers/{id} | Profile, latest prediction, evidence count, investigation IDs, recent plan/action links |
| GET /api/v1/customers/{id}/predictions | Offset/limit and actual prediction timestamps |
| POST /api/v1/evidence/upload | Multipart file; evidence IDs and row errors |
| POST /api/v1/customers/{id}/investigations | Idempotency-Key; empty body selects latest prediction and all supported sources |
| POST /api/v1/investigations/bulk | Idempotency-Key; customer_ids array up to 20, returns per-customer jobs |
| GET /api/v1/investigations/{id} | Investigation/prediction/customer IDs, signed SHAP log odds, hypotheses, and evidence |
| POST /api/v1/investigations/{id}/retention-plan | Optional revise boolean; returns revision, policy version and action proposals |
| GET /api/v1/plans/{id} | Plan and actions |
| POST /api/v1/actions/{id}/approve or /reject | Approver token; approve accepts optional consent_reference required by eligible external proposals |
| POST /api/v1/actions/{id}/execute | Operator token and Idempotency-Key; returns succeeded internal task or dry_run simulation |
| GET /api/v1/actions/{id} | Proposal status, approvals, executions, tasks, audit and outcomes |
| POST /api/v1/actions/{id}/outcomes | Resolution, customer response, observed_churn boolean/null, notes |
| GET /api/v1/tasks | Open follow-up tasks; due_only, limit, offset |
| GET /api/v1/analytics/overview | Latest predicted outcome counts and observed outcome records; incremental retention is null |

The list API has no customer-name search, profile columns, or workflow filters. The portfolio enriches the current page with individual customer records. Customer-ID search and workflow filters apply to that page. There are no workspace-wide investigation, plan, approval or import-history lists. Existing investigations and plans are accessed through customers and the action center uses the open-task endpoint. The server returns upload previews rather than pages of raw uploaded rows. Uploads show indeterminate request state; prediction jobs show reported row progress when available.

`src/api.ts` centralizes request timeouts, cancellation, errors, bearer headers and response types. The UI preserves backend eligibility and consent requirements and treats external action results as simulations.
