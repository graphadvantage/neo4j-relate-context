import {useEffect,useLayoutEffect,useRef,useState,type CSSProperties} from 'react';
import {LiveRecallObserver,hasPendingCodeRecall,cypherTokens,previewText,codeSummary,codeDateRange,type RecallBatch} from './recall-chyron-model';

import type {Snapshot, RecalledCode} from './topology-model';

function CodeRecallEntries({turns,state}: {turns: RecalledCode[]; state: string}) {
  if(!turns.length) return <span className="chyron-query">
    {state==='degraded'?'Code context unavailable':'No code turns returned'}
    {state==='pending_replication'?' · pending replication':''}
  </span>;
  return <>{turns.map((turn,index)=><span className="chyron-query chyron-code" key={index}>
    <span className="chyron-source">from {turn.agent || 'unknown agent'} · session {(turn.session || turn.session_key)?.slice(0,8) || 'unknown'}</span>
    <span className="chyron-meta">{codeDateRange(turn)}</span>
    {turn.state==='pending_replication' && <span className="chyron-warning">pending replication</span>}
    <span className="chyron-question">PROMPT: {previewText(turn.prompt) || '(not returned)'}</span>
    <span className="chyron-response">RECALL: {previewText(turn.response) || '(not returned)'}</span>
    {turn.partial_turn && <span className="chyron-warning">[partial turn]</span>}
    {turn.evidence_truncated && <span className="chyron-warning">[evidence truncated]</span>}
  </span>)}</>;
}

export function RecallChyron({snapshot,agent,project}: {snapshot: Snapshot; agent: string; project: string}) {
  const observer=useRef(new LiveRecallObserver());
  const [queue,setQueue]=useState<RecallBatch[]>([]);
  const pendingCode=hasPendingCodeRecall(snapshot,agent,project);
  useEffect(()=>{
    const incoming=observer.current.observe(snapshot,agent,project);
    if(incoming.length || pendingCode) setQueue(current=>[...current,...incoming]
      .filter(batch=>!pendingCode || batch.kind!=='Code' || batch.turns.length>0));
  },[snapshot,agent,project,pendingCode]);
  const next=queue[0];
  const batch=next?.kind==='Code' && !next.turns.length && pendingCode?undefined:next;
  const advance=()=>setQueue(current=>current.slice(1));
  const viewport=useRef<HTMLDivElement>(null),track=useRef<HTMLDivElement>(null);
  const [paused,setPaused]=useState(false);
  const togglePause=()=>setPaused(current=>!current);
  const [motion,setMotion]=useState({start:0,duration:60});
  useLayoutEffect(()=>{
    const measure=()=>{
      const start=viewport.current?.clientWidth || 0, width=track.current?.scrollWidth || 0;
      setMotion({start,duration:Math.max(3,(start+width)/200)});
    };
    measure();
    const observer=new ResizeObserver(measure);
    if(viewport.current) observer.observe(viewport.current);
    if(track.current) observer.observe(track.current);
    return ()=>observer.disconnect();
  },[batch?.id]);
  return <section className={'recall-chyron'+(paused?' paused':'')} aria-label="Recalled context">
    <span className="chyron-label">LIVE RECALL</span>
    <div className="chyron-window" ref={viewport} role={batch?'button':undefined} tabIndex={batch?0:undefined} aria-label={batch?(paused?'Resume recalled context':'Pause recalled context'):'Recalled context'} aria-pressed={batch?paused:undefined} title={batch?(paused?'Click to resume':'Click to pause'):undefined} onClick={batch?togglePause:undefined} onKeyDown={event=>{if(batch && (event.key==='Enter' || event.key===' ')){event.preventDefault();togglePause();}}}>
      {batch?<div key={batch.id} ref={track} className="chyron-track" onAnimationEnd={advance} style={{'--chyron-start':`${motion.start}px`,'--chyron-duration':`${motion.duration}s`} as CSSProperties}>
        <span className="chyron-meta">{batch.kind} · to {batch.agent} · {new Date(batch.timestamp).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}{batch.kind==='Code' && ` · ${codeSummary(batch.turns)}`}{batch.state==='degraded' && ' · degraded'}</span>
        {batch.kind==='Code'?<CodeRecallEntries turns={batch.turns} state={batch.state}/>:batch.queries.map((query,index)=><span className="chyron-query" key={index}>
          <span className="chyron-source">{query.source || 'Cypher'}{query.id ? ` · ${query.id.slice(0,8)}` : ''}</span>
          {query.question && <span className="chyron-question">{query.question.replace(/\s+/g,' ')}</span>}
          <code>{cypherTokens(query.cypher.replace(/[\r\n\t]+/g,' ')).map((token,i)=><span key={i} className={'cypher-'+token.kind}>{token.text}</span>)}</code>
        </span>)}
      </div>:<span className="chyron-waiting">Waiting for live recall…</span>}
    </div>
    {batch && <button className="chyron-next" onClick={advance} aria-label="Skip current recall">›</button>}
    {batch && <button className="chyron-pause" onClick={togglePause} aria-label={paused?'Resume recalled queries':'Pause recalled queries'} aria-pressed={paused}>{paused?'▶':'Ⅱ'}</button>}
  </section>;
}
