import {useQuery} from '@tanstack/react-query';
import {Link} from 'react-router-dom';
import {api} from './api';
import type {Analytics,CustomerRow} from './api';
import {useSession} from './session';
import {Badge,Empty,ErrorNotice,Loading,Page,percent} from './ui';

export function Overview({reports=false}:{reports?:boolean}){
  const {token}=useSession();
  const analytics=useQuery({queryKey:['analytics',token],queryFn:({signal})=>api<Analytics>('/analytics/overview',{token,signal}),enabled:!!token});
  const priority=useQuery({queryKey:['priority',token],queryFn:({signal})=>api<CustomerRow[]>('/customers?prediction=churn&sort=-risk&limit=5',{token,signal}),enabled:!!token&&!reports});
  const a=analytics.data;
  return <><Page title={reports?'Reports':'Overview'} description={reports?'Review model classifications and recorded customer outcomes.':'See current portfolio risk and accounts to prioritize.'}/>
    {!token?<section className="panel"><Empty title="Connect your workspace" action={<Link to="/settings" className="button primary">Enter operator token</Link>}>Access is required to view portfolio metrics.</Empty></section>:analytics.isPending?<Loading/>:<>
    <ErrorNotice error={analytics.error} retry={()=>analytics.refetch()}/>
    {a&&<div className="two">
      <section className="panel pad"><h2>Predicted risk</h2><p>Latest score per customer</p><dl className="numbers"><div><dt>Likely to churn</dt><dd>{a.latest_predictions.churn}</dd></div><div><dt>Likely to stay</dt><dd>{a.latest_predictions.stay}</dd></div></dl><progress aria-label="Likely churn share" max={a.latest_predictions.churn+a.latest_predictions.stay||1} value={a.latest_predictions.churn}/></section>
      <section className="panel pad"><h2>Recorded outcomes</h2><p>Outcome records may include multiple observations for a customer.</p><dl className="numbers"><div><dt>Churned</dt><dd>{a.outcome_observations.churn}</dd></div><div><dt>Stayed</dt><dd>{a.outcome_observations.stay}</dd></div><div><dt>Unknown</dt><dd>{a.outcome_observations.unknown}</dd></div></dl><p>Incremental retention has not been measured.</p></section>
    </div>}
    {!reports&&<section className="panel pad"><div className="section-line"><h2>Priority accounts</h2><Link to="/customers" className="button">Open portfolio</Link></div>{priority.isPending?<Loading/>:<ErrorNotice error={priority.error} retry={()=>priority.refetch()}/>}
      {priority.data?.length?<ul className="records">{priority.data.map(customer=><li key={customer.customer_id}><Link to={'/customers/'+customer.customer_id}>{customer.external_id}</Link><strong>{percent(customer.probability)}</strong><Badge value="Likely to churn"/></li>)}</ul>:priority.isSuccess&&<Empty title="No priority accounts">Accounts classified as likely to churn will appear here.</Empty>}
    </section>}</>}
  </>;
}
