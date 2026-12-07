import {useRef,useState} from 'react';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {Link,useSearchParams} from 'react-router-dom';
import {CloudUpload, FileSpreadsheet} from 'lucide-react';
import {api,checkFile,features,multipart,running} from './api';
import type {Dataset,Issue,Job} from './api';
import {useSession} from './session';
import {Badge,Empty,ErrorNotice,Page,Loading} from './ui';

const fields=['customerID',...features];
export function Imports(){
  const {token}=useSession(), cache=useQueryClient(), input=useRef<HTMLInputElement>(null);
  const [file,setFile]=useState<File>(),[dataset,setDataset]=useState<Dataset>(),[mapping,setMapping]=useState<Record<string,string>>({});
  const [params,setParams]=useSearchParams();
  const jobId=params.get('job')||'';
  const setJobId=(id:string)=>setParams(id?{job:id}:{},{replace:true});
  const [error,setError]=useState<unknown>(null),[busy,setBusy]=useState(''),[drag,setDrag]=useState(false);
  const [evidenceFile,setEvidenceFile]=useState<File>(),[evidenceResult,setEvidenceResult]=useState<{evidence_ids:string[];errors:Issue[]}>();
  const [evidenceError,setEvidenceError]=useState<unknown>(null),[evidenceBusy,setEvidenceBusy]=useState(false);
  const scoreKey=useRef('');
  const job=useQuery({queryKey:['job',token,jobId],enabled:!!jobId&&!!token,queryFn:async({signal})=>{
    const item=await api<Job>('/jobs/'+jobId,{token,signal});
    if(item.status==='completed'||item.status==='partial_completed'){void cache.invalidateQueries({queryKey:['customers']});void cache.invalidateQueries({queryKey:['analytics']});}
    return item;
  },refetchInterval:q=>running(q.state.data)?1300:false});
  const issues:Issue[]=job.data?.result.errors||dataset?.errors||[];
  const stage=jobId?running(job.data)||job.isPending?3:4:dataset?.status==='validated'?2:dataset?1:0;
  function choose(next?:File){if(!next)return;try{checkFile(next);setFile(next);setError(null);setDataset(undefined);setJobId('');scoreKey.current='';}catch(e){setError(e);}}
  async function perform(label:string,work:()=>Promise<void>){setBusy(label);setError(null);try{await work();}catch(e){setError(e);}finally{setBusy('');}}
  function apply(data:Dataset){setDataset(data);setMapping(data.mapping);}
  async function uploadEvidence(){
    if(!evidenceFile)return;
    setEvidenceBusy(true);setEvidenceError(null);setEvidenceResult(undefined);
    try{
      checkFile(evidenceFile);
      setEvidenceResult(await api('/evidence/upload',{token,method:'POST',body:multipart(evidenceFile)}));
      void cache.invalidateQueries({queryKey:['customer']});
    }catch(e){setEvidenceError(e);}finally{setEvidenceBusy(false);}
  }
  async function download(){
    await perform('Exporting',async()=>{
      const chunks:string[]=[];
      for(let offset=0;;offset+=200){
        const csv=await api<string>('/jobs/'+jobId+'/predictions?format=csv&limit=200&offset='+offset,{token,csv:true});
        const headerEnd=csv.indexOf('\n');
        const rows=csv.slice(headerEnd+1);
        if(!offset||rows)chunks.push(offset?rows:csv);
        if(offset+200 >= (job.data?.result.scored||0))break;
      }
      const url=URL.createObjectURL(new Blob(chunks,{type:'text/csv;charset=utf-8'}));
      const link=document.createElement('a');link.href=url;link.download='predictions.csv';link.click();
      window.setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
  }
  return <><Page title="Data imports" description="Validate customer records before starting a batch churn prediction."/>
    {!token?<section className="panel"><Empty title="Operator access required" action={<Link className="button primary" to="/settings">Connect workspace</Link>}>Enter your operator token to upload and score a dataset.</Empty></section>:<>
    <ol className="steps">{['Select file','Map columns','Review validation','Score records','Review results'].map((step,i)=><li key={step} className={stage===i?'current':stage>i?'done':''} aria-current={stage===i?'step':undefined}><span>{i+1}</span>{step}</li>)}</ol>
    <section className="panel pad stack"><h2>Customer dataset</h2>
    <div className={'drop '+(drag?'drag':'')} onDragOver={e=>{e.preventDefault();setDrag(true);}} onDragLeave={()=>setDrag(false)} onDrop={e=>{e.preventDefault();setDrag(false);if(!busy&&!running(job.data))choose(e.dataTransfer.files[0]);}}>
      <CloudUpload size={31}/><h3>{file?file.name:'Drop a customer file here'}</h3><p>CSV or XLSX · Up to 5 MB</p><input ref={input} className="sr" tabIndex={-1} type="file" accept=".csv,.xlsx" aria-label="Customer data file" onChange={e=>{choose(e.target.files?.[0]);e.target.value='';}}/><button disabled={!!busy||running(job.data)} onClick={()=>input.current?.click()}>{file?'Choose another file':'Browse files'}</button>
    </div>
    {file&&!dataset&&<div className="form-actions"><button className="primary" disabled={!!busy} onClick={()=>perform('Validating',async()=>apply(await api<Dataset>('/datasets/upload',{token,method:'POST',body:multipart(file)})))}><FileSpreadsheet size={16}/> Validate file</button></div>}
    {busy&&<p role="status">{busy}…</p>}<ErrorNotice error={error}/>
    {!dataset&&<details><summary>Required columns</summary><p>{fields.join(', ')}. Blank TotalCharges values are supported.</p></details>}
    </section>
    {dataset&&<section className="panel pad stack"><div className="section-line"><h2>Validation and mapping</h2><Badge value={dataset.status}/></div><p>{dataset.rows} rows{dataset.valid!==undefined?' · '+dataset.valid+' valid · '+dataset.invalid+' invalid':''}</p>
      <details open={dataset.status==='mapping_required'||undefined}><summary>Review column mapping</summary><form className="stack" onSubmit={e=>{e.preventDefault();void perform('Validating mapping',async()=>{apply(await api<Dataset>('/datasets/'+dataset.id+'/map',{token,method:'POST',body:mapping}));scoreKey.current='';setJobId('');});}}>
        <div className="mapping">{fields.map(field=><label key={field}>{field}<select aria-label={field} required value={mapping[field]||''} onChange={e=>setMapping({...mapping,[field]:e.target.value})}><option value="">Select column</option>{dataset.headers.map(h=><option key={h}>{h}</option>)}</select></label>)}</div>
        <div><button disabled={!!busy||running(job.data)||new Set(Object.values(mapping)).size!==fields.length||fields.some(field=>!mapping[field])}>Apply mapping</button></div>
      </form></details>
      {!!dataset.preview?.length&&<div className="table-scroll" tabIndex={0} aria-label="Validation preview"><table><thead><tr><th>Row</th><th>Customer</th>{features.map(key=><th key={key}>{key}</th>)}</tr></thead><tbody>{dataset.preview.map(row=><tr key={row.row}><td>{row.row}</td><td>{row.customerID}</td>{features.map(key=><td key={key}>{row.attributes[key]??'—'}</td>)}</tr>)}</tbody></table></div>}
      {issues.length>0&&<details open><summary>Row errors ({issues.length} shown)</summary><ul className="issues">{issues.map(issue=><li key={issue.row}>Row {issue.row}{issue.customerID?' · '+issue.customerID:''} · {issue.reason}</li>)}</ul></details>}
      {dataset.status==='validated'&&!jobId&&<div><button className="primary" disabled={!dataset.valid||!!busy||fields.some(field=>mapping[field]!==dataset.mapping[field])} onClick={()=>perform('Submitting prediction job',async()=>{scoreKey.current ||= crypto.randomUUID();const started=await api<Job>('/datasets/'+dataset.id+'/score',{token,method:'POST',key:scoreKey.current});setJobId(started.id);})}>Run predictions</button></div>}
    </section>}
    {jobId&&<section className="panel pad stack" aria-live="polite"><h2>Prediction job</h2>{job.isPending&&<Loading/>}<ErrorNotice error={job.error} retry={()=>job.refetch()}/>{job.data&&<><div><Badge value={job.data.status}/></div>{job.data.progress&&<div><progress max={job.data.progress.total} value={job.data.progress.processed}/><p>{job.data.progress.processed} of {job.data.progress.total} rows processed</p></div>}{job.data.result.error&&<p>{job.data.result.error}. {running(job.data)?'The worker will retry.':'Choose the file again to submit a new job.'}</p>}{job.data.result.scored!==undefined&&<p>{job.data.result.scored} scored · {job.data.result.invalid} invalid</p>}{!!job.data.result.scored&&<div className="form-actions"><Link className="button primary" to="/customers">View customers</Link><button disabled={!!busy} onClick={download}>Export predictions</button></div>}</>}</section>}
    <section className="panel pad stack"><h2>Supporting evidence</h2><p>Upload support, billing, usage, or feedback records for already scored customers.</p>
      <details><summary>Evidence file columns</summary><p>customerID, source, source_id, occurred_at, category, description. Use a timezone-aware timestamp.</p></details>
      <label>Evidence file<input type="file" accept=".csv,.xlsx" onChange={e=>{setEvidenceFile(e.target.files?.[0]);setEvidenceError(null);setEvidenceResult(undefined);}}/></label>
      <div><button disabled={!evidenceFile||evidenceBusy} onClick={uploadEvidence}>{evidenceBusy?'Uploading…':'Upload evidence'}</button></div>
      <ErrorNotice error={evidenceError}/>{evidenceResult&&<div aria-live="polite"><p>{evidenceResult.evidence_ids.length} evidence records available · {evidenceResult.errors.length} row errors</p><ul className="issues">{evidenceResult.errors.map(issue=><li key={issue.row}>Row {issue.row} · {issue.reason}</li>)}</ul></div>}
    </section>
    </>}
  </>;
}
