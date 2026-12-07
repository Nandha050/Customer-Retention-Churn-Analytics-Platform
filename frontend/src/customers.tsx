import {useMemo,useState} from 'react';
import {Link} from 'react-router-dom';
import {useQueries,useQuery} from '@tanstack/react-query';
import {createColumnHelper, flexRender, getCoreRowModel, useReactTable} from '@tanstack/react-table';
import type {VisibilityState, RowSelectionState} from '@tanstack/react-table';
import {FileUp, Search, SlidersHorizontal, Users, ChartNoAxesCombined, ShieldCheck} from 'lucide-react';
import {api} from './api';
import type {Analytics,Customer,CustomerRow} from './api';
import {useSession} from './session';
import {Badge,date,Empty,ErrorNotice,Loading,Page,percent} from './ui';

const size=20;
const helper=createColumnHelper<CustomerRow>();
export function Customers(){
  const {token}=useSession();
  const [filter,setFilter]=useState(''),[sort,setSort]=useState('-risk'),[page,setPage]=useState(0);
  const [search,setSearch]=useState(''),[workflow,setWorkflow]=useState('');
  const [selection,setSelection]=useState<RowSelectionState>({});
  const [visibility,setVisibility]=useState<VisibilityState>(()=>{try{return JSON.parse(localStorage.getItem('retention.columns')||'{}');}catch{return {};}});
  const [bulkError,setBulkError]=useState<unknown>(null),[bulkPending,setBulkPending]=useState(false);
  const [bulkJobs,setBulkJobs]=useState<string[]>([]);
  const analytics=useQuery({queryKey:['analytics',token],queryFn:({signal})=>api<Analytics>('/analytics/overview',{token,signal}),enabled:!!token});
  const result=useQuery({queryKey:['customers',token,filter,sort,page],queryFn:({signal})=>api<CustomerRow[]>('/customers?'+new URLSearchParams({sort,limit:String(size+1),offset:String(page*size),...(filter?{prediction:filter}:{})}),{token,signal}),enabled:!!token});
  const rows=useMemo(()=>result.data?.slice(0,size)||[],[result.data]);
  const details=useQueries({queries:rows.map(row=>({queryKey:['customer',token,row.customer_id],queryFn:({signal}:{signal:AbortSignal})=>api<Customer>('/customers/'+row.customer_id,{token,signal})}))});
  const record=Object.fromEntries(rows.map((row,i)=>[row.customer_id,details[i].data]));
  const shown=rows.filter(row=>row.external_id.toLowerCase().includes(search.trim().toLowerCase())&&(!workflow||
    workflow==='investigated'&&!!record[row.customer_id]?.investigations.length||
    workflow==='awaiting_approval'&&record[row.customer_id]?.plan_actions.some(a=>a.status===workflow)));
  const columns=[
    helper.display({id:'select',header:()=> <input type="checkbox" aria-label="Select visible customers" checked={!!shown.length&&shown.every(r=>selection[r.customer_id])} onChange={e=>setSelection(e.target.checked?Object.fromEntries(shown.map(r=>[r.customer_id,true])):{})}/>,cell:({row})=><input type="checkbox" aria-label={'Select '+row.original.external_id} checked={row.getIsSelected()} onChange={row.getToggleSelectedHandler()}/>,enableHiding:false}),
    helper.accessor('external_id',{header:'Customer',cell:({row,getValue})=><Link className="customer-name" to={'/customers/'+row.original.customer_id}>{getValue()}</Link>,enableHiding:false}),
    helper.display({id:'contract',header:'Contract',cell:({row})=>record[row.original.customer_id]?.profile?.attributes.Contract ?? '—'}),
    helper.display({id:'tenure',header:'Tenure',cell:({row})=>{const tenure=record[row.original.customer_id]?.profile?.attributes.tenure;return tenure==null?'—':tenure+' mo';}}),
    helper.accessor('probability',{header:()=> <button className="sort-button" onClick={()=>{setSort(sort==='risk'?'-risk':'risk');resetPage();}}>Churn probability {sort==='risk'?'↑':'↓'}</button>,cell:({getValue})=><div className="risk"><span>{percent(getValue())}</span><progress aria-label="Churn probability" value={getValue()} max={1}/></div>}),
    helper.accessor('prediction',{header:'Prediction',cell:({getValue})=><Badge value={getValue()?'Likely to churn':'Likely to stay'}/>}),
    helper.display({id:'workflow',header:'Investigation',cell:({row})=>{const d=record[row.original.customer_id];return d?<Badge value={d.investigations.length?'Completed':'Not started'}/>: '—';}}),
    helper.accessor('created_at',{header:'Last scored',cell:({getValue})=>date(getValue())}),
    helper.display({id:'open',header:'',cell:({row})=><Link className="button small" to={'/customers/'+row.original.customer_id}>View<span className="sr"> {row.original.external_id}</span></Link>,enableHiding:false}),
  ];
  const table=useReactTable({data:shown,columns,autoResetAll:false,getCoreRowModel:getCoreRowModel(),getRowId:r=>r.customer_id,state:{rowSelection:selection,columnVisibility:visibility},onRowSelectionChange:setSelection,onColumnVisibilityChange:next=>setVisibility(old=>{const value=typeof next==='function'?next(old):next;localStorage.setItem('retention.columns',JSON.stringify(value));return value;})});
  function resetPage(){setPage(0);setSelection({});}
  const selected=Object.keys(selection).filter(id=>selection[id]&&shown.some(row=>row.customer_id===id));
  async function bulk(){
    setBulkPending(true);setBulkError(null);setBulkJobs([]);
    try {const jobs=await api<{id:string}[]>('/investigations/bulk',{token,method:'POST',key:crypto.randomUUID(),body:{customer_ids:selected}});setBulkJobs(jobs.map(job=>job.id));setSelection({});}
    catch(e){setBulkError(e);} finally{setBulkPending(false);}
  }
  const jobs=useQueries({queries:bulkJobs.map(id=>({queryKey:['job',token,id],queryFn:({signal}:{signal:AbortSignal})=>api<{id:string;status:string}>('/jobs/'+id,{token,signal}),refetchInterval:(q:{state:{data?:{status:string}}})=>!q.state.data||['queued','running'].includes(q.state.data.status)?1100:false}))});
  const stats=analytics.data?.latest_predictions;
  const cards=[{name:'Scored customers',value:stats?stats.churn+stats.stay:undefined,icon:Users,v:'all'},{name:'Likely to churn',value:stats?.churn,icon:ChartNoAxesCombined,v:'churn'},{name:'Likely to stay',value:stats?.stay,icon:ShieldCheck,v:'stay'}];
  return <><Page title="Customer portfolio" description="Review churn risk and investigate the accounts that need attention." action={<Link className="button primary" to="/imports"><FileUp size={17}/> Upload customers</Link>}/>
    <div className="metrics">{cards.map(({name,value,icon:Icon,v})=><button className="metric" key={name} onClick={()=>{setFilter(v==='all'?'':v);resetPage();}} aria-pressed={filter===(v==='all'?'':v)}><Icon size={19}/><div><span>{name}</span><strong>{value?.toLocaleString()??'—'}</strong></div></button>)}</div>
    <section className="panel"><div className="panel-heading"><div><h2>Scored accounts</h2><p>Latest prediction for each customer</p></div><details className="columns"><summary><SlidersHorizontal size={16}/> Columns</summary><div>{table.getAllLeafColumns().filter(c=>c.getCanHide()).map(c=><label key={c.id}><input type="checkbox" checked={c.getIsVisible()} onChange={c.getToggleVisibilityHandler()}/> {({probability:'Churn probability',prediction:'Prediction',created_at:'Last scored',workflow:'Investigation',contract:'Contract',tenure:'Tenure'} as Record<string,string>)[c.id]}</label>)}</div></details></div>
    <div className="toolbar"><label className="search"><Search size={17}/><input aria-label="Search customer IDs on this page" placeholder="Search customer ID on this page" value={search} onChange={e=>setSearch(e.target.value)}/></label><select aria-label="Prediction filter" value={filter} onChange={e=>{setFilter(e.target.value);resetPage();}}><option value="">All predictions</option><option value="churn">Likely to churn</option><option value="stay">Likely to stay</option></select><select aria-label="Workflow filter on this page" value={workflow} onChange={e=>setWorkflow(e.target.value)}><option value="">All workflows on page</option><option value="investigated">Investigation completed</option><option value="awaiting_approval">Awaiting approval</option></select></div>
    {selected.length>0&&<div className="toolbar"><span>{selected.length} selected</span><button disabled={bulkPending} onClick={bulk}>Investigate selected</button></div>}
    <ErrorNotice error={bulkError}/>{bulkJobs.length>0&&<p className="inset" role="status">{jobs.filter(job=>job.data?.status==='completed').length} of {bulkJobs.length} investigations completed. {jobs.filter(job=>job.isError||job.data?.status==='failed').length} failed. <button onClick={()=>details.forEach(item=>item.refetch())}>Refresh customer records</button></p>}
    {!token?<Empty title="Connect your workspace" action={<Link className="button primary" to="/settings">Enter operator token</Link>}>Add your access token to view scored customers and their latest predictions.</Empty>:result.isPending?<Loading/>:result.error?<ErrorNotice error={result.error} retry={()=>result.refetch()}/>:<>
    <div className="table-scroll" tabIndex={0} aria-label="Scrollable customer table"><table><thead>{table.getHeaderGroups().map(group=><tr key={group.id}>{group.headers.map(h=><th key={h.id} scope="col">{flexRender(h.column.columnDef.header,h.getContext())}</th>)}</tr>)}</thead><tbody>{table.getRowModel().rows.map(row=><tr key={row.id}>{row.getVisibleCells().map(c=><td key={c.id}>{flexRender(c.column.columnDef.cell,c.getContext())}</td>)}</tr>)}</tbody></table></div>
    {!shown.length&&<Empty title={rows.length?'No matching accounts':'No scored customers'} action={!rows.length&&page===0&&!filter?<Link to="/imports" className="button">Upload customer data</Link>:undefined}>{rows.length?'Change the search or workflow filter to see more accounts.':'Scored accounts appear here after a prediction job finishes.'}</Empty>}
    <footer className="table-footer"><span>Page {page+1} · {shown.length} displayed</span><div><button disabled={!page} onClick={()=>{setPage(page-1);setSelection({});}}>Previous</button><button disabled={(result.data?.length||0)<=size} onClick={()=>{setPage(page+1);setSelection({});}}>Next</button></div></footer></>}
    </section><p className="footnote">Predictions describe model-estimated risk. Customer investigations provide supporting context.</p>
  </>;
}
