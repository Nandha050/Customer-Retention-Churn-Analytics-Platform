import * as Dialog from '@radix-ui/react-dialog';
import { AlertCircle, X, Inbox } from 'lucide-react';
import type {ReactNode} from 'react';

export const percent = (number: number) => new Intl.NumberFormat(undefined,{style:'percent',maximumFractionDigits:2}).format(number);
export const date = (value: string) => new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'}).format(new Date(value));
const labels: Record<string,string> = {succeeded:'Completed', dry_run:'Dry run', partial_completed:'Completed with row errors', insufficient_evidence:'Insufficient evidence', supported_hypothesis:'Supported hypothesis', awaiting_approval:'Awaiting approval'};
export const human = (value: string) => labels[value] || value.replace(/([a-z])([A-Z])/g,'$1 $2').replaceAll('_',' ').replace(/^./, c=>c.toUpperCase());
export function Badge({value,tone}:{value:string;tone?:string}) {
  const color = tone || (['succeeded','completed','approved','closed','Likely to stay'].includes(value)?'good':['failed','rejected','Likely to churn'].includes(value)?'bad':['awaiting_approval','insufficient_evidence','partial_completed','queued','running'].includes(value)?'warn':'neutral');
  return <span className={'badge '+color}>{human(value)}</span>;
}
export function ErrorNotice({error,retry}:{error:unknown;retry?:()=>void}) {
  return error ? <div className="error" role="alert"><AlertCircle size={17}/><span>{error instanceof Error?error.message:String(error)}</span>{retry&&<button onClick={retry}>Retry</button>}</div> : null;
}
export function Loading(){return <div className="loading" role="status"><span className="spinner"/> Loading…</div>;}
export function Empty({title,children,action}:{title:string;children:ReactNode;action?:ReactNode}){
  return <div className="empty"><span className="empty-icon"><Inbox size={23}/></span><h3>{title}</h3><p>{children}</p>{action}</div>;
}
export function Page({title,description,action}:{title:string;description:string;action?:ReactNode}){
  return <header className="page-heading"><div><h1>{title}</h1><p>{description}</p></div>{action}</header>;
}
export function Modal({title,description,open,onChange,children}:{title:string;description:string;open:boolean;onChange:(open:boolean)=>void;children:ReactNode}){
  return <Dialog.Root open={open} onOpenChange={onChange}><Dialog.Portal><Dialog.Overlay className="overlay"/><Dialog.Content className="dialog"><Dialog.Title>{title}</Dialog.Title><Dialog.Description>{description}</Dialog.Description><Dialog.Close asChild><button className="icon close" aria-label="Close"><X size={18}/></button></Dialog.Close>{children}</Dialog.Content></Dialog.Portal></Dialog.Root>;
}
