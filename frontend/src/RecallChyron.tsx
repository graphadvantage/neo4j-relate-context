import {useEffect,useLayoutEffect,useRef,useState,type CSSProperties} from 'react';
import {LiveRecallObserver,cypherTokens,type RecallBatch} from './recall-chyron-model';

import type {Snapshot} from './topology-model';

export function RecallChyron({snapshot,agent,project}: {snapshot: Snapshot; agent: string; project: string}) {
  const observer=useRef(new LiveRecallObserver());
  const [queue,setQueue]=useState<RecallBatch[]>([]);
  useEffect(()=>{
    const incoming=observer.current.observe(snapshot,agent,project);
    if(incoming.length) setQueue(current=>[...current,...incoming]);
  },[snapshot,agent,project]);
  const batch=queue[0];
  const advance=()=>setQueue(current=>current.slice(1));
  const viewport=useRef<HTMLDivElement>(null),track=useRef<HTMLDivElement>(null);
  const [paused,setPaused]=useState(false);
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
  return <section className={'recall-chyron'+(paused?' paused':'')} aria-label="Recalled queries">
    <span className="chyron-label">LIVE RECALL</span>
    <div className="chyron-window" ref={viewport} tabIndex={batch?0:undefined} aria-label="Recalled question and Cypher; focus or hover to pause">
      {batch?<div key={batch.id} ref={track} className="chyron-track" onAnimationEnd={advance} style={{'--chyron-start':`${motion.start}px`,'--chyron-duration':`${motion.duration}s`} as CSSProperties}>
        <span className="chyron-meta">{batch.agent} · {new Date(batch.timestamp).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</span>
        {batch.queries.map((query,index)=><span className="chyron-query" key={index}>
          <span className="chyron-source">{query.source || 'Cypher'}{query.id ? ` · ${query.id.slice(0,8)}` : ''}</span>
          {query.question && <span className="chyron-question">{query.question.replace(/\s+/g,' ')}</span>}
          <code>{cypherTokens(query.cypher.replace(/[\r\n\t]+/g,' ')).map((token,i)=><span key={i} className={'cypher-'+token.kind}>{token.text}</span>)}</code>
        </span>)}
      </div>:<span className="chyron-waiting">Waiting for live recall…</span>}
    </div>
    {batch && <button className="chyron-next" onClick={advance} aria-label="Skip current recall">›</button>}
    {batch && <button className="chyron-pause" onClick={()=>setPaused(!paused)} aria-label={paused?'Resume recalled queries':'Pause recalled queries'} aria-pressed={paused}>{paused?'▶':'Ⅱ'}</button>}
  </section>;
}
