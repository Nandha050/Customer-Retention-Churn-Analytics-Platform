import {useEffect,useRef,useState} from 'react';
import {Link,useParams,useSearchParams} from 'react-router-dom';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import { FlaskConical, ListChecks, Search, ShieldCheck } from 'lucide-react';
import {api,running} from './api';
import type {Action,ActionDetail,Customer,Investigation,Job,Plan,Prediction,Task} from './api';
import {useSession} from './session';
import {Badge,date,Empty,ErrorNotice,human,Loading,Modal,Page,percent} from './ui';

export function CustomerDetail(){
  const {id='',runId}=useParams(),{token}=useSession(),cache=useQueryClient();
  const [params,setParams]=useSearchParams();
  const jobId=params.get('job')||'';
  const [planId,setPlanId]=useState(''),[busy,setBusy]=useState(''),[error,setError]=useState<unknown>(null);
  const investigationKey=useRef('');
  const customer=useQuery({queryKey:['customer',token,id],queryFn:({signal})=>api<Customer>('/customers/'+id,{token,signal}),enabled:!!token});
  const history=useQuery({queryKey:['predictions',token,id],queryFn:({signal})=>api<Prediction[]>('/customers/'+id+'/predictions?limit=20',{token,signal}),enabled:!!token});
  const job=useQuery({queryKey:['job',token,jobId],queryFn:({signal})=>api<Job>('/jobs/'+jobId,{token,signal}),enabled:!!token&&!!jobId,refetchInterval:q=>running(q.state.data)?1100:false});
  const latestId=job.data?.result.investigation_id||customer.data?.investigations[0];
  const selected=job.data?.result.investigation_id||runId||latestId;
  const run=useQuery({queryKey:['investigation',token,selected],queryFn:({signal})=>api<Investigation>('/investigations/'+selected,{token,signal}),enabled:!!token&&!!selected});
  const completedId=job.data?.result.investigation_id;
  useEffect(()=>{if(completedId){void cache.invalidateQueries({queryKey:['customer',token,id]});}},[completedId,cache,token,id]);
  const recentPlan=planId||(!runId||runId===latestId?customer.data?.plan_actions[0]?.id:undefined);
  const plan=useQuery({queryKey:['plan',token,recentPlan],queryFn:({signal})=>api<Plan>('/plans/'+recentPlan,{token,signal}),enabled:!!token&&!!recentPlan});
  const currentPlan=plan.data?.investigation_id===selected?plan.data:undefined;
  const record=customer.data, prediction=record?.latest_prediction;
  const report=run.data?.customer_id===id?run.data.report:undefined;
  async function perform(label:string,work:()=>Promise<void>){setBusy(label);setError(null);try{await work();}catch(e){setError(e);}finally{setBusy('');}}
  function investigate(){
    return perform('Submitting investigation',async()=>{
      investigationKey.current ||= crypto.randomUUID();
      const next=await api<Job>('/customers/'+id+'/investigations',{token,method:'POST',key:investigationKey.current,body:{}});
      setParams({job:next.id},{replace:true});setPlanId('');investigationKey.current='';
    });
  }
  return <><Link className="back" to="/customers">Customers / Portfolio</Link>
    <Page title={record?.external_id||'Customer details'} description={runId?'Customer investigation':'Review the latest score, investigation evidence, and retention actions.'}
      action={prediction&&<div className="form-actions"><Link className="button" to={'/voice?customer='+encodeURIComponent(id)}>Start voice conversation</Link><button className="primary" disabled={!!busy||!!jobId&&(job.isPending||running(job.data))} onClick={investigate}><Search size={17}/> Investigate customer</button></div>}/>
    {!token?<section className="panel"><Empty title="Workspace access required" action={<Link to="/settings" className="button">Enter token</Link>}>Connect to view this customer.</Empty></section>:customer.isPending?<Loading/>:customer.error?<ErrorNotice error={customer.error} retry={()=>customer.refetch()}/>:record&&<>
      <ErrorNotice error={error}/>{busy&&<p role="status">{busy}…</p>}
      <div className="detail-grid"><div className="stack">
        <section className="panel pad"><div className="section-line"><h2>Prediction summary</h2>{prediction&&<Badge value={prediction.prediction?'Likely to churn':'Likely to stay'}/>}</div>{prediction?<><div className="prediction-value">{percent(prediction.probability)}</div><p>Estimated churn probability · Threshold {percent(prediction.threshold)} · Scored {date(prediction.created_at)}</p></>:<p>No prediction available.</p>}</section>
        <section className="panel pad stack"><div className="section-line"><h2>Customer investigation</h2>{job.data&&<Badge value={job.data.status}/>}</div>
          <div aria-live="polite">{jobId&&job.isPending&&<Loading/>}{running(job.data)&&<p>Investigation {job.data?.status}. Status updates automatically.</p>}{job.data?.status==='failed'&&<p>Investigation failed. Use Investigate customer to start another run.</p>}</div>
          <ErrorNotice error={job.error} retry={()=>job.refetch()}/><ErrorNotice error={run.error} retry={()=>run.refetch()}/>{selected&&run.isPending&&<Loading/>}
          {!selected&&!jobId&&<Empty title="No investigation yet">Start an investigation to review model contributions and available evidence.</Empty>}
          {selected&&run.isSuccess&&!report&&<ErrorNotice error="This investigation belongs to a different customer."/>}
          {report&&run.data&&<><p>Completed {date(run.data.created_at)} · <Link to={'/customers/'+id+'/investigations/'+run.data.id}>Open investigation</Link></p>
            <h3>Findings</h3><ul className="findings">{report.hypotheses.map((finding,index)=><li key={index}><Badge value={finding.status}/><p>{finding.rationale}</p>{finding.evidence_ids.map(evidenceId=><a className="evidence-link" key={evidenceId} href={'#evidence-'+evidenceId} onClick={e=>{e.preventDefault();document.getElementById('evidence-'+evidenceId)?.focus();}}>View evidence</a>)}</li>)}</ul>
            <h3>Model risk contributors</h3><p>Signed SHAP contributions describe changes to the model’s log odds. A positive value increases the estimated risk.</p>
            <ul className="contributions">{report.shap.factors.map(factor=><li key={factor.feature}><div><strong>{human(factor.feature)}</strong><small>{factor.value??'Not provided'}</small></div><span className={factor.contribution>0?'positive':'negative'}>{factor.contribution>0?'+':''}{factor.contribution.toFixed(3)}</span></li>)}</ul>
            <h3>Supporting evidence</h3>{report.evidence.length?<ul className="findings">{report.evidence.map(item=><li id={'evidence-'+item.id} tabIndex={-1} key={item.id}><strong>{human(item.source)} · {item.source_id}</strong><small>{date(item.occurred_at)} · {human(item.category)}</small><p>{item.description}</p></li>)}</ul>:<p>No qualifying evidence was available for this investigation.</p>}
          </>}
        </section>
        <section className="panel pad"><h2>Customer information</h2>{record.profile&&<dl className="attributes">{Object.entries(record.profile.attributes).map(([name,value])=><div key={name}><dt>{human(name)}</dt><dd>{value??'Not provided'}</dd></div>)}</dl>}</section>
        <section className="panel pad"><h2>Customer history</h2><ErrorNotice error={history.error} retry={()=>history.refetch()}/><ul className="records">{history.data?.map(item=><li key={item.id}><span>Prediction recorded <small>{date(item.created_at)}</small></span><strong>{percent(item.probability)}</strong><Badge value={item.prediction?'Likely to churn':'Likely to stay'}/></li>)}
        {record.investigations.map(item=><li key={item}><Link to={'/customers/'+id+'/investigations/'+item}>Investigation {item.slice(0,8)}</Link><Badge value="Completed"/></li>)}
        {[...new Set(record.plan_actions.map(a=>a.id))].map(item=><li key={item}><button onClick={()=>setPlanId(item)}>Review plan {item.slice(0,8)}</button></li>)}</ul>
        {planId&&plan.data&&!currentPlan&&<PlanPanel plan={plan.data}/>}
        </section>
      </div><aside className="stack">
        <section className="panel pad stack"><div className="section-line"><h2>Retention plan</h2><ListChecks size={19}/></div>
          <p>Review recommendations separately from the investigation findings.</p>
          <ErrorNotice error={plan.error} retry={()=>plan.refetch()}/>
          {currentPlan?<PlanPanel plan={currentPlan}/>:recentPlan&&plan.isPending?<Loading/>:<p>No plan for this investigation.</p>}
          {report&&selected&&<button className={currentPlan?'':'primary'} disabled={!!busy} onClick={()=>perform('Preparing plan',async()=>{const newPlan=await api<Plan>('/investigations/'+selected+'/retention-plan',{token,method:'POST',body:{revise:!!currentPlan}});cache.setQueryData(['plan',token,newPlan.id],newPlan);setPlanId(newPlan.id);void cache.invalidateQueries({queryKey:['customer',token,id]});})}>{currentPlan?'Create plan revision':'Generate retention plan'}</button>}
        </section>
        <section className="panel pad"><h2>Evidence on record</h2><div className="prediction-value">{record.evidence_count}</div><p>Records linked to this account.</p></section>
      </aside></div>
    </>}</>;
}
function PlanPanel({plan}:{plan:Plan}){
  return <div className="stack"><small>Revision {plan.revision} · {date(plan.created_at)}</small>{plan.actions.map(action=><div className="proposal" key={action.id}><div className="section-line"><strong>{human(action.proposal.type)}</strong><Badge value={action.status}/></div><p>{action.proposal.rationale}</p><small>{human(action.proposal.owner)} team · {human(action.proposal.urgency)} priority · {action.proposal.eligible?'Eligible':'Ineligible'}</small><small>{action.proposal.projected_cost===null?'Cost unavailable':'Projected cost '+action.proposal.projected_cost} · {action.proposal.evidence_ids.length} cited records</small><Link to={'/actions/'+action.id} className="button small">Review action</Link></div>)}</div>;
}

export function ActionCenter(){
  const {token}=useSession(),[due,setDue]=useState(false),[page,setPage]=useState(0);
  const tasks=useQuery({queryKey:['tasks',token,due,page],queryFn:({signal})=>api<Task[]>('/tasks?limit=21&offset='+page*20+'&due_only='+due,{token,signal}),enabled:!!token});
  return <><Page title="Action center" description="Review open follow-ups and return to customer plans for approvals."/>
    <section className="panel pad stack"><div className="section-line"><h2>Open follow-ups</h2><label className="inline"><input type="checkbox" checked={due} onChange={e=>{setDue(e.target.checked);setPage(0);}}/> Due only</label></div>
    {!token?<Empty title="Workspace access required" action={<Link to="/settings" className="button">Enter token</Link>}>Connect to view your follow-up tasks.</Empty>:tasks.isPending?<Loading/>:tasks.error?<ErrorNotice error={tasks.error} retry={()=>tasks.refetch()}/>:tasks.data?.length?<><ul className="records">{tasks.data.slice(0,20).map(task=><li key={task.id}><Link to={'/actions/'+task.action_id}>{human(task.owner)} follow-up</Link><span>Due {date(task.due_at)}</span><Badge value={task.status}/></li>)}</ul></>:<Empty title="No open tasks">Completed internal actions create follow-up tasks here.</Empty>}
    {token&&<div className="form-actions"><button disabled={!page} onClick={()=>setPage(page-1)}>Previous</button><button disabled={(tasks.data?.length||0)<21} onClick={()=>setPage(page+1)}>Next</button></div>}
    </section><section className="panel pad"><h2>Approvals and execution history</h2><p>Open an individual customer’s retention plan to review its proposals and action history.</p><Link className="button" to="/customers">Open customer portfolio</Link></section></>;
}

export function ActionPage(){
  const {id=''}=useParams(),{token,approver}=useSession(),cache=useQueryClient();
  const [operation,setOperation]=useState<'approve'|'reject'|'execute'|'outcomes'|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState<unknown>(null),[consent,setConsent]=useState('');
  const [resolution,setResolution]=useState('resolved'),[response,setResponse]=useState('none'),[observed,setObserved]=useState(''),[notes,setNotes]=useState('');
  const action=useQuery({queryKey:['action',token,id],queryFn:({signal})=>api<ActionDetail>('/actions/'+id,{token,signal}),enabled:!!token});
  const data=action.data;
  const plan=useQuery({queryKey:['actionPlan',token,data?.plan_id],queryFn:({signal})=>api<Plan>('/plans/'+data?.plan_id,{token,signal}),enabled:!!token&&!!data});
  const run=useQuery({queryKey:['actionInvestigation',token,plan.data?.investigation_id],queryFn:({signal})=>api<Investigation>('/investigations/'+plan.data?.investigation_id,{token,signal}),enabled:!!token&&!!plan.data});
  const owner=useQuery({queryKey:['customer',token,run.data?.customer_id],queryFn:({signal})=>api<Customer>('/customers/'+run.data?.customer_id,{token,signal}),enabled:!!token&&!!run.data});
  async function submit(){
    if(!operation)return;
    setBusy(true);setError(null);
    try{
      await api<Action>('/actions/'+id+'/'+operation,{token:['approve','reject'].includes(operation)?approver:token,method:'POST',
        key:operation==='execute'?'execute-'+id:undefined,
        body:operation==='approve'?{consent_reference:consent.trim()||null}:operation==='outcomes'?{resolution,response,observed_churn:observed===''?null:observed==='true',notes}:undefined});
      setOperation(null);setConsent('');setNotes('');
      await Promise.all([action.refetch(),...['plan','tasks','analytics','customer'].map(key=>cache.invalidateQueries({queryKey:[key]}))]);
    }catch(e){setError(e);}finally{setBusy(false);}
  }
  const simulation=data?.proposal.mode==='dry_run';
  return <><Link className="back" to={run.data?'/customers/'+run.data.customer_id+'/investigations/'+run.data.id:'/actions'}>{owner.data?'Customer '+owner.data.external_id:'Action center'}</Link>
    <Page title={data?human(data.proposal.type):'Action details'} description="Review eligibility, approval decisions, execution results, and follow-up."/>
    {!token?<section className="panel"><Empty title="Workspace access required" action={<Link to="/settings" className="button">Enter token</Link>}>Connect to review this action.</Empty></section>:action.isPending?<Loading/>:action.error?<ErrorNotice error={action.error} retry={()=>action.refetch()}/>:data&&<>
    <div className="two"><section className="panel pad stack"><div className="section-line"><h2>Recommendation</h2><Badge value={data.status}/></div><p>{data.proposal.rationale}</p><dl className="attributes"><div><dt>Responsible team</dt><dd>{human(data.proposal.owner)}</dd></div><div><dt>Priority</dt><dd>{human(data.proposal.urgency)}</dd></div><div><dt>Eligibility</dt><dd>{data.proposal.eligible?'Eligible':'Ineligible'}</dd></div><div><dt>Mode</dt><dd>{simulation?'Simulation':'Internal task'}</dd></div></dl>
      {run.data&&<Link to={'/customers/'+run.data.customer_id+'/investigations/'+run.data.id}>{data.proposal.evidence_ids.length} cited records · View investigation</Link>}
    </section><section className="panel pad stack"><div className="section-line"><h2>Action controls</h2>{simulation?<FlaskConical size={19}/>:<ShieldCheck size={19}/>}</div>
      <p>{simulation?'Execution records a simulation. It will not contact a customer or change an account.':'Execution creates an internal follow-up task after approval.'}</p>
      {data.status==='awaiting_approval'&&<>{!approver&&<Link to="/settings">Add an approver token</Link>}<div className="form-actions"><button className="primary" disabled={!approver||!data.proposal.eligible} onClick={()=>{setError(null);setOperation('approve');}}>Approve</button><button disabled={!approver} onClick={()=>{setError(null);setOperation('reject');}}>Reject</button></div></>}
      {data.status==='approved'&&<div><button className="primary" onClick={()=>{setError(null);setOperation('execute');}}>{simulation?'Run simulation':'Execute action'}</button></div>}
      {data.status==='succeeded'&&<div><button className="primary" onClick={()=>{setError(null);setOperation('outcomes');}}>Record outcome</button></div>}
    </section></div>
    <section className="panel pad"><h2>History and follow-up</h2><ul className="records timeline">{data.audit.map(event=><li key={event.id}><strong>{human(event.event)}</strong><span>{event.actor}</span><small>{date(event.created_at)}</small></li>)}</ul>
      {data.executions.map(event=><p key={event.id}><Badge value={event.status}/> {event.result.integration==='mock'?'Simulation recorded':'Internal task created'}</p>)}
      {data.tasks.map(task=><p key={task.id}>{human(task.owner)} follow-up · Due {date(task.due_at)} · <Badge value={task.status}/></p>)}
      {data.outcomes.map(item=><div className="proposal" key={item.id}><strong>{human(item.observation.resolution)} · {human(item.observation.response)}</strong><p>{item.observation.observed_churn===null?'Churn outcome unknown':item.observation.observed_churn?'Churned':'Stayed'} · {date(item.created_at)}</p><p>{item.observation.notes}</p></div>)}
    </section>
    <Modal title={operation==='outcomes'?'Record outcome':human(operation||'Action')} description={operation==='execute'?(simulation?'Record a simulation using this approved proposal.':'Create one follow-up task for the responsible team.'):operation==='reject'?'Reject this proposal. This decision is final.':operation==='outcomes'?'Record what happened after this internal action.':'Record the approval decision for this proposal.'} open={!!operation} onChange={open=>{if(!open&&!busy)setOperation(null);}}>
      <form className="stack" onSubmit={e=>{e.preventDefault();void submit();}}>
        {operation==='approve'&&data.proposal.consent_required&&<label>Consent reference<input maxLength={128} value={consent} required onChange={e=>setConsent(e.target.value)}/></label>}
        {operation==='outcomes'&&<><label>Resolution<select value={resolution} onChange={e=>setResolution(e.target.value)}><option value="open">Open</option><option value="resolved">Resolved</option><option value="unresolved">Unresolved</option></select></label>
          <label>Customer response<select value={response} onChange={e=>setResponse(e.target.value)}><option value="none">None recorded</option><option value="accepted">Accepted</option><option value="declined">Declined</option><option value="no_response">No response</option></select></label>
          <label>Observed churn<select value={observed} onChange={e=>setObserved(e.target.value)}><option value="">Unknown</option><option value="true">Churned</option><option value="false">Stayed</option></select></label><label>Notes<textarea maxLength={2000} value={notes} onChange={e=>setNotes(e.target.value)}/></label></>}
        <ErrorNotice error={error}/><div className="form-actions"><button type="button" disabled={busy} onClick={()=>setOperation(null)}>Cancel</button><button className="primary" disabled={busy}>{busy?'Saving…':'Confirm'}</button></div>
      </form>
    </Modal></>}
  </>;
}
