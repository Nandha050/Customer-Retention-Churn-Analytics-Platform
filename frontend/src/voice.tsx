import {useEffect,useRef,useState} from 'react';
import {Link,useSearchParams} from 'react-router-dom';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {Mic,MicOff,Square,Volume2} from 'lucide-react';
import {api,multipart} from './api';
import type {Customer,Issue} from './api';
import {useSession} from './session';
import {Badge,ErrorNotice,Page} from './ui';
import type {Room} from 'livekit-client';

type Credentials={url:string;token:string;agent_identity:string};
type Turn={role:'user'|'assistant';text:string};
type Candidate={category:'price_concern'|'service_concern';quote:string};
const states:Record<string,string>={idle:'Ready to start',connecting:'Connecting',listening:'Listening',transcribing:'Transcribing',thinking:'Preparing reply',speaking:'Speaking',ended:'Session ended'};

export function VoicePage(){
  const {token}=useSession();
  const [params]=useSearchParams();
  const customerId=params.get('customer');
  const cache=useQueryClient();
  const customer=useQuery({queryKey:['customer',token,customerId],enabled:!!token&&!!customerId,
    queryFn:({signal})=>api<Customer>('/customers/'+encodeURIComponent(customerId!),{token,signal})});
  const room=useRef<Room|null>(null), generation=useRef(0), speaker=useRef<HTMLDivElement>(null);
  const [state,setState]=useState('idle'),[turns,setTurns]=useState<Turn[]>([]);
  const [error,setError]=useState<unknown>(null),[blocked,setBlocked]=useState(false),[muted,setMuted]=useState(false),[connected,setConnected]=useState(false);
  const [drafts,setDrafts]=useState<(Candidate & {id:string;selected:boolean;occurredAt:string})[]|null>(null);
  const [reviewBusy,setReviewBusy]=useState(false),[reviewError,setReviewError]=useState<unknown>(null),[saved,setSaved]=useState(false);
  useEffect(()=>()=>{generation.current++;void room.current?.disconnect();},[]);
  async function end(){
    generation.current++;
    const active=room.current;room.current=null;
    setConnected(false);setState('ended');setBlocked(false);
    await active?.disconnect();
    speaker.current?.replaceChildren();
  }
  async function start(){
    const attempt=++generation.current;
    setState('connecting');setError(null);setTurns([]);setMuted(false);setBlocked(false);
    setDrafts(null);setReviewError(null);setSaved(false);
    try{
      if(!navigator.mediaDevices?.getUserMedia)throw new Error('Open this page on localhost or HTTPS to use the microphone.');
      const sdk=await import('livekit-client');
      const credentials=await api<Credentials>('/voice/sessions',{token,method:'POST'});
      if(attempt!==generation.current)return;
      const active=new sdk.Room();
      room.current=active;
      active.on(sdk.RoomEvent.TrackSubscribed,(track,_publication,participant)=>{
        if(participant.identity===credentials.agent_identity && track.kind===sdk.Track.Kind.Audio){
          const element=track.attach();
          element.setAttribute('data-assistant-audio','');
          speaker.current?.append(element);
        }
      });
      active.on(sdk.RoomEvent.TrackUnsubscribed,track=>track.detach().forEach(element=>element.remove()));
      active.on(sdk.RoomEvent.AudioPlaybackStatusChanged,()=>setBlocked(!active.canPlaybackAudio));
      active.on(sdk.RoomEvent.DataReceived,(bytes,participant,_kind,topic)=>{
        if(topic!=='voice'||participant?.identity!==credentials.agent_identity)return;
        try{
          const message=JSON.parse(new TextDecoder().decode(bytes));
          if((message.state==='assistant'||message.state==='user')&&typeof message.text==='string'){
            setTurns(previous=>[...previous,{role:message.state,text:message.text}]);
          }else if(message.state==='error'||message.state==='notice'){
            setError(message.text);
          }else if(typeof message.state==='string'&&Object.hasOwn(states,message.state)){
            if(message.state==='transcribing')setError(null);
            setState(message.state);
          }
        }catch{/* Ignore malformed room messages. */}
      });
      active.on(sdk.RoomEvent.ParticipantDisconnected,participant=>{if(participant.identity===credentials.agent_identity){setError('The assistant left the room. Start a new session to continue.');void end();}});
      active.on(sdk.RoomEvent.Disconnected,()=>{if(room.current===active){room.current=null;setConnected(false);setState('ended');speaker.current?.replaceChildren();}});
      await active.connect(credentials.url,credentials.token);
      if(attempt!==generation.current){await active.disconnect();return;}
      await active.startAudio().catch(()=>setBlocked(true));
      await active.localParticipant.setMicrophoneEnabled(true,{echoCancellation:true,noiseSuppression:true});
      if(attempt!==generation.current){await active.disconnect();return;}
      setConnected(true);
      setState(previous=>previous==='connecting'?'listening':previous);
    }catch(problem){
      if(attempt!==generation.current)return;
      await end();
      setError(problem instanceof DOMException && problem.name==='NotAllowedError'?'Microphone permission was denied. Allow it in the browser and try again.':problem);
    }
  }
  async function toggle(){
    try{await room.current?.localParticipant.setMicrophoneEnabled(muted);setMuted(!muted);}
    catch(problem){setError(problem);}
  }
  async function review(){
    setReviewBusy(true);setReviewError(null);
    try{
      const speech=turns.filter(turn=>turn.role==='user').slice(-8).map(turn=>turn.text);
      const result=await api<{candidates:Candidate[]}>('/voice/feedback',{token,method:'POST',body:{turns:speech}});
      const occurredAt=new Date().toISOString();
      setDrafts(result.candidates.map(candidate=>({...candidate,id:crypto.randomUUID(),selected:false,occurredAt})));
    }catch(problem){setReviewError(problem);}finally{setReviewBusy(false);}
  }
  async function saveFeedback(){
    if(!customer.data||!drafts)return;
    setReviewBusy(true);setReviewError(null);
    try{
      const header='customerID,source,source_id,occurred_at,category,description';
      const values=drafts.filter(item=>item.selected).map(item=>[
        customer.data.external_id,'feedback',item.id,item.occurredAt,item.category,item.quote,
      ].map(value=>'"'+value.replaceAll('"','""')+'"').join(','));
      const file=new File([[header,...values].join('\n')+'\n'],'voice-feedback.csv',{type:'text/csv'});
      const result=await api<{evidence_ids:string[];errors:Issue[]}>('/evidence/upload',{token,method:'POST',body:multipart(file)});
      if(result.errors.length)throw new Error(result.errors.map(issue=>issue.reason).join('; '));
      if(!result.evidence_ids.length)throw new Error('No feedback was saved.');
      setSaved(true);
      void cache.invalidateQueries({queryKey:['customer',token,customerId]});
    }catch(problem){setReviewError(problem);}finally{setReviewBusy(false);}
  }
  return <><Page title="Voice conversation" description="Speak with the local English assistant using your browser microphone."/>
    <section className="panel pad stack"><div className="section-line"><h2>Microphone and speaker</h2><div role="status"><Badge value={states[state]}/></div></div>
      {customer.data&&<p>Customer <Link to={'/customers/'+customer.data.id}>{customer.data.external_id}</Link></p>}
      <ErrorNotice error={customer.error} retry={()=>customer.refetch()}/>
      <p>Speak one turn at a time and wait for the assistant to finish. Audio and transcripts are kept in memory for this session.</p>
      <div className="form-actions">
        {!connected&&state!=='connecting'&&(token?<button className="primary" onClick={()=>void start()}><Mic size={17}/> Start conversation</button>:<Link className="button primary" to="/settings">Enter operator token</Link>)}
        {connected&&<button onClick={()=>void toggle()}>{muted?<MicOff size={17}/>:<Mic size={17}/>} {muted?'Unmute microphone':'Mute microphone'}</button>}
        {(connected||state==='connecting')&&<button onClick={()=>void end()}><Square size={16}/> End conversation</button>}
        {blocked&&<button onClick={()=>void room.current?.startAudio().then(()=>setBlocked(false)).catch(setError)}><Volume2 size={17}/> Enable speaker</button>}
      </div><ErrorNotice error={error}/><div ref={speaker}/></section>
    <section className="panel pad stack"><h2>Transcript</h2>{!turns.length?<p>Recognized speech and assistant replies will appear here.</p>:null}
      <ol className="findings" aria-live="polite">{turns.map((turn,i)=><li key={i} data-role={turn.role}><strong>{turn.role==='assistant'?'Assistant':'You'}</strong><p>{turn.text}</p></li>)}</ol>
    </section>
    {state==='ended'&&turns.some(turn=>turn.role==='user')&&<section className="panel pad stack">
      <h2>Review feedback</h2><p>Review extracted customer quotes before saving them as evidence.</p>
      <ErrorNotice error={reviewError}/>
      {!drafts&&<div><button disabled={reviewBusy} onClick={()=>void review()}>{reviewBusy?'Extracting…':'Extract feedback'}</button></div>}
      {drafts?.length===0&&<p>No specific price or service concern was extracted from the spoken turns.</p>}
      {drafts?.map(item=><label className="proposal" key={item.id}><span className="section-line"><span>{item.category==='price_concern'?'Price concern':'Service concern'}</span><input type="checkbox" checked={item.selected} disabled={saved||reviewBusy} onChange={e=>setDrafts(drafts.map(draft=>draft.id===item.id?{...draft,selected:e.target.checked}:draft))}/></span><span>{item.quote}</span></label>)}
      {!!drafts?.length&&(!customer.data?<p>Start from a customer profile to attach reviewed feedback to that account.</p>:saved?
        <div className="form-actions"><span role="status">Feedback saved as customer evidence.</span><Link className="button primary" to={'/customers/'+customer.data.id}>Open customer investigation</Link></div>:
        <div><button className="primary" disabled={reviewBusy||!drafts.some(item=>item.selected)} onClick={()=>void saveFeedback()}>{reviewBusy?'Saving…':'Save selected feedback'}</button></div>)}
    </section>}
  </>;
}
