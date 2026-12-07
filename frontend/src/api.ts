export type Id = string;
export type Attributes = Record<string, string | number | null>;
export interface Prediction { id: Id; customer_id: Id; probability: number; prediction: 0 | 1; threshold: number; created_at: string; model_version: string }
export interface CustomerRow extends Prediction { external_id: string }
export interface Customer { id: Id; external_id: string; latest_prediction: Prediction | null; profile: {attributes: Attributes; created_at: string} | null; investigations: Id[]; evidence_count: number; plan_actions: {id: Id; action_id: Id | null; status: string | null}[] }
export interface Issue { row: number; customerID?: string; reason: string }
export interface Dataset { id: Id; filename: string; revision: number; status: 'mapping_required' | 'validated'; headers: string[]; mapping: Record<string,string>; rows: number; valid?: number; invalid?: number; errors?: Issue[]; preview?: {row: number; customerID: string; attributes: Attributes}[] }
export interface Job { id: Id; status: string; attempts: number; progress?: {total: number; processed: number}; result: {total?: number; scored?: number; invalid?: number; errors?: Issue[]; error?: string; investigation_id?: Id} }
export interface Evidence {id: Id; source: string; source_id: string; description: string; occurred_at: string; category: string; provenance: string}
export interface Investigation {id: Id; customer_id: Id; prediction_id: Id; created_at: string; report: {root_cause: string; hypotheses: {status: string; rationale: string; evidence_ids: Id[]}[]; evidence: Evidence[]; shap: {units: string; factors: {feature: string; value: string | number | null; contribution: number}[]}}}
export interface Action {id: Id; plan_id: Id; status: string; created_at: string; proposal: {type: string; owner: string; urgency: string; rationale: string; evidence_ids: Id[]; eligible: boolean; consent_required: boolean; approval_required: boolean; projected_cost: number | null; mode: 'internal' | 'dry_run'}}
export interface Task {id: Id; action_id: Id; owner: string; due_at: string; status: string}
export interface ActionDetail extends Action {audit: {id: Id; event: string; actor: string; created_at: string}[]; approvals: {id: Id; actor: string; decision: string; created_at: string}[]; tasks: Task[]; executions: {id: Id; status: string; result: {integration: string; due_at?: string; task_id?: Id}}[]; outcomes: {id: Id; actor: string; created_at: string; observation: {resolution: string; response: string; observed_churn: boolean | null; notes: string}}[]}
export interface Plan {id: Id; investigation_id: Id; revision: number; created_at: string; policy_version: string; actions: Action[]}
export interface Analytics {latest_predictions: {churn: number; stay: number}; outcome_observations: {churn: number; stay: number; unknown: number}; incremental_retention: null}
export interface Model {model: string; threshold: number; features: string[]; categories: Record<string,string[]>; version: string}
export const features = ['Contract','tenure','InternetService','MonthlyCharges','OnlineSecurity','TotalCharges','MultipleLines','PaymentMethod','TechSupport','PaperlessBilling'];
export const running = (job?: Job) => !!job && ['queued','running'].includes(job.status);

const base = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
type Options = {token?: string; signal?: AbortSignal; body?: object; method?: 'POST'; key?: string; csv?: boolean};
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
async function request<T>(path: string, options: Options = {}): Promise<T> {
  const timeout = AbortSignal.timeout(30_000);
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;
  const headers = new Headers();
  if (options.token) headers.set('Authorization', 'Bearer ' + options.token);
  if (options.key) headers.set('Idempotency-Key', options.key);
  let body: BodyInit | undefined;
  if (options.body instanceof FormData) body = options.body;
  else if (options.body) {
    headers.set('Content-Type','application/json');
    body = JSON.stringify(options.body);
  }
  let response;
  try { response = await fetch(base + path, {headers, body, signal, method: options.method || 'GET'}); }
  catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, timeout.aborted ? 'The request timed out. Try again.' : 'The backend is unreachable. Check that it is running.');
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const messages: Record<number, string> = {401:'Enter a valid access token in Settings.',403:'This token does not have permission for this operation.',404:'This record is unavailable.',422:'Check the submitted fields and file format.',503:'The backend or database is unavailable. Try again.'};
    throw new ApiError(response.status, typeof payload.detail === 'string' && ![401,403].includes(response.status) ? payload.detail : messages[response.status] || 'The request failed. Try again.');
  }
  return (options.csv ? response.text() : response.json()) as Promise<T>;
}
export const api = <T,>(path: string, options: Options) => request<T>('/api/v1' + path, options);
export const readiness = (signal: AbortSignal) => request<{status: string}>('/ready', {signal});
export function multipart(file: File) { const body = new FormData(); body.append('file',file); return body; }
export function checkFile(file: File) {
  if (!/\.(csv|xlsx)$/i.test(file.name)) throw new Error('Choose a CSV or XLSX file.');
  if (!file.size || file.size > 5_000_000) throw new Error('Choose a nonempty file up to 5 MB.');
}
