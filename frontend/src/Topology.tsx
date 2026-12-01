import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {RecallChyron} from './RecallChyron';
import ELK from 'elkjs/lib/elk.bundled.js';
import { reportConsoleError } from './diagnostics';
import { padRecallRows, recallLaneHeight, recallLanePath, topologyLayoutInput } from './topology-layout';
import { ActivityObserver } from './activity-observer';
import { projectLabel, projectOptions, savedUserIntentCount, savedCoworkRecallHits, savedCypherQueriesRecalled, savedCypherQueriesReused, savedCypherQueriesAdapted, savedCaptureCounts, topologyGraph, topologyView, type Box, type CaptureEvent as Event, type Snapshot } from './topology-model';
export type { Snapshot } from './topology-model';
const elk = new ELK();

function FlowDots({path,activity,x,y,recall=false}: {path: string; activity: string; x: number; y: number; recall?: boolean}) {
  const group=useRef<SVGGElement>(null);
  const animations=useRef<(SVGAnimateMotionElement | null)[]>([]);
  const count=4, duration=1.8;
  useLayoutEffect(()=>{
    // Start motion before paint. Keep uninitialized particles hidden and anchor
    // their local origin at the actual edge source, never the canvas origin.
    group.current?.setAttribute('visibility','hidden');
    try {
      animations.current.forEach((animation,index)=>{
        if(!animation) throw Error('Missing animation element');
        animation.beginElementAt(-index*duration/count);
      });
      group.current?.setAttribute('visibility','visible');
    } catch {
      reportConsoleError('Topology animation','Could not initialize path particles.');
    }
    return ()=>group.current?.setAttribute('visibility','hidden');
  },[path,activity]);
  return <g ref={group} transform={`translate(${x},${y})`} visibility="hidden" aria-hidden="true">{Array.from({length:count},(_,index)=><circle key={index} r="3.5" className={'flow-particle'+(recall ? ' recall' : '')} fill={recall ? '#00ffff' : '#39ff14'}>
    <animateMotion ref={element=>{animations.current[index]=element as SVGAnimateMotionElement | null;}} path={path} dur={`${duration}s`} calcMode="paced" repeatCount="indefinite" begin="indefinite"/>
  </circle>)}</g>;
}

export function Topology({ snapshot, osUser, onOSUserChange }: { snapshot: Snapshot; osUser: string; onOSUserChange: (osUser: string) => void }) {
  const [agent, setAgent] = useState(''), [project, setProject] = useState('');
  const [history, setHistory] = useState(false);
  const [copyStatus, setCopyStatus] = useState('');
  const [clearingErrors, setClearingErrors] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [layout, setLayout] = useState<{ positions: Map<string, Box>; width: number; height: number; structure: string }>({ positions: new Map(), width: 1200, height: 380, structure: '' });
  const [layoutError, setLayoutError] = useState(false);
  const [clock, setClock] = useState(Date.now());
  useEffect(() => { const timer = window.setInterval(() => setClock(Date.now()), 1000); return () => window.clearInterval(timer); }, []);
  const { events, records } = useMemo(() => topologyView(snapshot, history, agent, project, clock), [snapshot, history, agent, project, clock]);
  const observer=useRef(new ActivityObserver());
  const received=useMemo(()=>observer.current.observe(snapshot,Date.now()),[snapshot]);
  const diagram = topologyGraph(records, snapshot.enterprise, snapshot.replication.state, clock, snapshot.origin==='aura' ? undefined : received, (snapshot.recalls || []).filter(r=>(!agent || r.agent===agent) && (!project || r.project===project)));
  const activeNodes = new Set(diagram.edges.filter(e => e.active && e.activityId).flatMap(e => [...e.sources, ...e.targets]));
  const structure = JSON.stringify({ nodes: diagram.boxes.map(b => b.id).sort(), edges: diagram.edges.map(e => e.id).sort() });
  useEffect(() => {
    let canceled = false;
    elk.layout(topologyLayoutInput(diagram.boxes, diagram.edges)).then(result => { if (!canceled) {
      const positions=new Map((result.children || []).map(n=>[n.id,{id:n.id,title:'',subtitle:'',kind:'',x:n.x,y:n.y}]));
      const padded=padRecallRows(diagram.boxes,diagram.edges,positions);
      setLayout({positions:padded.positions,width:result.width || 1200,height:(result.height || 380)+padded.extraHeight,structure});
      setLayoutError(false);
    } }).catch(() => { if (!canceled) {setLayoutError(true);reportConsoleError('Topology layout','Could not lay out the graph.');} });
    return () => { canceled = true; };
    // Counts and response statuses don't move the topology.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structure]);
  const recallEdges=diagram.edges.filter(e=>e.kind==='recall').sort((a,b)=>a.targets[0].localeCompare(b.targets[0]));
  const recallY=(actor: string)=>recallLaneHeight(actor,diagram.boxes,diagram.edges,layout.positions);
  const viewTop=Math.min(0,...recallEdges.map(e=>recallY(e.actor!)-20))-52;
  const viewWidth=Math.max(layout.width,...recallEdges.map(e=>(layout.positions.get(e.sources[0])?.x ?? 0)+208+32+24));
  const columnHeaders=[['host','HOST OS USER'],['agent','AGENT'],['project','PROJECT/REPO'],
    ['server','MCP'],['store','LOCAL MEMORY'],['aura','ENTERPRISE MEMORY']].map(([kind,label])=>{
      const centers=diagram.boxes.filter(box=>box.kind===kind).map(box=>layout.positions.get(box.id)?.x)
        .filter((x): x is number=>Number.isFinite(x)).map(x=>x+104);
      return {kind,label,x:centers.length ? centers.reduce((sum,x)=>sum+x,0)/centers.length : undefined};
    });
  const saved=savedCaptureCounts(snapshot,agent,project,clock);
  const intents=savedUserIntentCount(snapshot,agent,project);
  const queriesAdapted=savedCypherQueriesAdapted(snapshot,agent,project);
  const queriesReused=savedCypherQueriesReused(snapshot,agent,project);
  const queriesRecalled=savedCypherQueriesRecalled(snapshot,agent,project);
  const coworkHits=savedCoworkRecallHits(snapshot,agent,project);
  const projects=projectOptions(snapshot,history,agent);
  useEffect(()=>{if(project && !projects.some(p=>p.value===project)) setProject('');},[project,JSON.stringify(projects)]);
  const requests = events.filter(e => e.kind === 'request');
  const detail = requests.find(e => e.id === selected);
  const response = detail ? events.find(e => e.kind === 'response' && e.call_id === detail.call_id) : undefined;
  const state = (e: Event) => events.find(r => r.kind === 'response' && r.call_id === e.call_id);
  return <main className="topology">
    <div className="section-heading"><div><div className="eyebrow">OBSERVE THE FLOW</div><h1>Context, in motion.</h1><p>{snapshot.origin==='aura' ? 'Recorded OS user topologies from enterprise Aura memory.' : history ? 'Historical capture routes, including disconnected servers.' : 'Current connections → agent databases → enterprise context.'}</p></div><div className="filters"><label>Host OS User<select aria-label="Filter Host OS User" value={osUser==='local' ? snapshot.local_os_user_id || 'local' : osUser} onChange={e=>onOSUserChange(e.target.value===snapshot.local_os_user_id ? 'local' : e.target.value)}><option value="all">All OS users</option>{!snapshot.local_os_user_id && <option value="local">Local OS user</option>}{(snapshot.os_users || []).map(h=><option key={h.id} value={h.id}>{h.name}{h.id===snapshot.local_os_user_id ? ' (local)' : ''}</option>)}</select></label><label>View<select aria-label="Topology view" value={history ? 'history' : 'current'} onChange={e => {setHistory(e.target.value === 'history'); setAgent(''); setProject('');}}><option value="current">{snapshot.origin==='aura' ? 'Recorded connections' : 'Current connections'}</option><option value="history">Capture history</option></select></label><label>Agent<select aria-label="Filter agent" value={agent} onChange={e => setAgent(e.target.value)}><option value="">All agents</option>{[...new Set((history ? snapshot.events : snapshot.routes || []).map(e => e.agent || 'Unspecified'))].sort().map(a => <option key={a}>{a}</option>)}</select></label><label>Project<select aria-label="Filter project" value={project} onChange={e => setProject(e.target.value)}><option value="">All projects</option>{projects.map(p => <option key={p.value} value={p.value}>{p.label}</option>)}</select></label></div></div>
    {snapshot.os_user_status==='unavailable' && <div className="notice" role="status">Aura OS user topology is unavailable. {snapshot.origin==='aura' ? 'Showing the last retrieved records, if available.' : 'Local connections remain available.'}</div>}
    {snapshot.origin==='aura' && <p className="muted">{snapshot.os_user_updated_at ? `Retrieved from Aura ${new Date(snapshot.os_user_updated_at).toLocaleString()}. Remote heartbeat and replication status are not available.` : snapshot.os_user_status==='disabled' ? 'Configure enterprise Aura memory to view other OS users.' : snapshot.os_user_status==='unavailable' ? 'Could not retrieve OS user topology from Aura.' : 'Loading recorded OS user topology from Aura…'}</p>}
    <div className="metrics"><div><strong>{new Set(records.map(e => e.username)).size}</strong><span>Host OS users</span></div><div><strong>{new Set(records.map(e => JSON.stringify([e.username,e.agent,e.server]))).size}</strong><span>MCP sources</span></div><div title="Persisted totals across all connections, filtered by agent and project"><strong>{saved.requests}</strong><span>Tool requests saved</span></div><div title={intents===null ? `Enterprise intent totals: ${snapshot.intent_stats?.state || 'pending'}` : 'Distinct saved user intents in enterprise memory, filtered by originating agent and project'}><strong>{intents===null ? '—' : intents}</strong><span>User intents saved</span></div><div title="Persisted query submissions across all connections, including previous sessions"><strong>{saved.cyphers}</strong><span>Queries saved</span></div><div title={queriesRecalled===null ? `Cypher recall totals: ${snapshot.query_recall_stats?.state || 'pending'}` : 'Cypher statements returned by recall_context, including historical captured responses. Each returned occurrence counts, including repeats; filtered by agent and project.'}><strong>{queriesRecalled===null ? '—' : queriesRecalled}</strong><span>Queries recalled</span></div><div title={queriesReused===null ? `Cypher reuse totals: ${snapshot.query_reuse_stats?.state || 'pending'}` : 'Explicit source-query-ID receipts classified as exact reuse. Each saved query execution counts once; repeated executions count separately. Client-reported attribution, not inferred from matching text. Replicated Aura evidence, filtered by OS user, agent and project.'}><strong>{queriesReused===null ? '—' : queriesReused}</strong><span>Queries reused</span></div><div title={queriesAdapted===null ? `Cypher adaptation totals: ${snapshot.query_reuse_stats?.state || 'pending'}` : 'Explicitly reported adaptations linked to an earlier source query. Each query execution counts once; repeated executions count separately. Client-reported evidence; historical unreported adaptations are unknown. Filtered by OS user, agent and project.'}><strong>{queriesAdapted===null ? '—' : queriesAdapted}</strong><span>Queries adapted</span></div><div title={coworkHits===null ? `Cowork recall totals: ${snapshot.cowork_stats?.state || 'pending'}` : 'Code recall requests returning repository evidence from another agent. Counted since tracking began; filtered by requesting agent and project. Retrieval does not prove reuse.'}><strong>{coworkHits===null ? '—' : coworkHits}</strong><span>Cowork recall hits</span></div><div><strong className="replication">{snapshot.replication.state}</strong><span>Aura snapshot replication</span></div></div>
    {snapshot.errors.length > 0 && <div className="notice error" role="alert">Capture backlog: {snapshot.errors.map(e => `${e.file} at byte ${e.offset} (${e.error})`).join('; ')}. The collector will retry; offsets advance only after persistence.</div>}
    <RecallChyron key={JSON.stringify([osUser,agent,project])} snapshot={snapshot} agent={agent} project={project}/>
    <section className="diagram-panel"><div className="panel-heading"><h2>Harvesting topology</h2><span>ELK layout · latest {snapshot.window.toLocaleString()} saved events</span></div>
      {records.length === 0 && <div className="empty"><h2>{snapshot.os_user_status==='loading' ? 'Loading OS user topology…' : snapshot.origin==='aura' ? 'No capture records for this selection.' : 'Waiting for discovered MCP connections.'}</h2>{snapshot.origin==='aura' ? <p>Capture records appear here after each OS user replicates them to Aura.</p> : <><p>Reconnect a wrapped server to register its agent and database automatically.</p><code>relate-tap --name neo4j-mcp -- neo4j-mcp</code><p>Older server names remain available under Capture history.</p></>}</div>}
      <div className="diagram-scroll">{layoutError ? <div role="alert">Could not lay out the graph. Tool activity remains available below.</div> : <svg role="img" aria-label="Live context harvesting topology" viewBox={`0 ${viewTop} ${viewWidth} ${Math.max(layout.height, 240)-viewTop}`} style={{ minWidth: Math.min(viewWidth, 1050), height: Math.max(960,layout.height-viewTop) }}>
        <defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0 0 L7 3.5 L0 7" fill="#4a6a70"/></marker><marker id="arrow-recall" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0 0 L7 3.5 L0 7" fill="#00ffff"/></marker></defs>
        {layout.structure===structure && <g className="topology-column-headers">
          {columnHeaders.filter(header=>header.x!==undefined).map(header=><text key={header.kind} data-column={header.kind} x={header.x} y={viewTop+25} textAnchor="middle">{header.label}</text>)}
          <line x1="32" x2={viewWidth-32} y1={viewTop+40} y2={viewTop+40}/>
        </g>}
        {diagram.edges.filter(e=>e.kind!=='recall').map(e => { const a = layout.positions.get(e.sources[0]), b = layout.positions.get(e.targets[0]); if (layout.structure !== structure || !a || !b || ![a.x,a.y,b.x,b.y].every(Number.isFinite)) return null; const x = a.x! + 208, y = a.y! + 38, bx = b.x!, by = b.y! + 38; const path=`M${x} ${y} C${(x+bx)/2} ${y},${(x+bx)/2} ${by},${bx} ${by}`; return <g key={e.id} data-flow-active={!!e.active} data-flow-source={e.sources[0]} data-flow-target={e.targets[0]} data-flow-agent={e.actor}><path className={'flow-line ' + (e.active ? 'hot' : e.disabled ? 'disabled' : '')} d={path} fill="none" markerEnd="url(#arrow)"><title>{e.active ? 'Observed activity' : e.disabled ? 'Destination configured; remote push not confirmed' : 'Capture route'}</title></path>{e.active && e.activityId && <FlowDots key={e.activityId} path={`M0 0 C${(bx-x)/2} 0,${(bx-x)/2} ${by-y},${bx-x} ${by-y}`} x={x} y={y} activity={e.activityId}/>}</g>; })}
        {recallEdges.map(e=>{
          const from=layout.positions.get(e.sources[0]),to=layout.positions.get(e.targets[0]);
          if(layout.structure!==structure || !from || !to || ![from.x,from.y,to.x,to.y].every(Number.isFinite)) return null;
          const laneY=recallY(e.actor!);
          const geometry=recallLanePath(from,to,laneY);
          const agentName=diagram.boxes.find(b=>b.id===e.targets[0])?.title;
          return <g key={e.id} data-flow-kind="recall" data-flow-active={!!e.active} data-flow-source={e.sources[0]} data-flow-target={e.targets[0]} data-flow-agent={e.actor}>
            <path className={'flow-line recall'+(e.active ? ' hot' : '')} d={geometry.path} fill="none" markerEnd="url(#arrow-recall)"><title>{e.detail || 'Recall via relate-memory-mcp · '+agentName}</title></path>
            <text className="recall-label" x={(geometry.x+to.x!+104)/2} y={laneY-6} textAnchor="middle">Recall · {agentName}</text>
            {e.active && e.activityId && <FlowDots key={e.activityId} path={geometry.relative} x={geometry.x} y={geometry.y} activity={e.activityId} recall/>}
          </g>;
        })}
        {diagram.boxes.map(b => { const p = layout.positions.get(b.id); return layout.structure === structure && p && <g key={b.id} transform={`translate(${p.x},${p.y})`} data-node-active={activeNodes.has(b.id)} className={'graph-node ' + b.kind + (activeNodes.has(b.id) ? ' active' : '')}><title>{b.title} · {b.subtitle}</title><rect width="208" height="76" rx="9"/><circle cx="18" cy="23" r="4"/><text x="32" y="28" className="node-title">{b.title.length > 28 ? b.title.slice(0, 27) + '…' : b.title}</text><text x="16" y="54" className="node-subtitle">{b.subtitle.length > 32 ? b.subtitle.slice(0,31) + '…' : b.subtitle}</text></g>; })}
      </svg>}</div>
      <div className="diagram-key"><span><i className="dot" style={{background:'#39ff14'}}/>Active capture path</span><span><i className="dot" style={{background:'#00ffff'}}/>Recall via memory MCP</span><span>New activity stays visible for 6 seconds</span><span>Local writes and pushes use observed commit status.</span></div>
    </section>
    <div className="activity-grid"><section className="activity"><div className="panel-heading"><h2>Tool activity</h2><span>{requests.length > 100 ? 'Latest 100 requests' : `${requests.length} requests in window`}</span></div><div className="activity-list">{requests.slice(-100).reverse().map(e => { const r = state(e); return <button key={e.id} className={'activity-row ' + (selected === e.id ? 'selected' : '')} onClick={() => setSelected(e.id)}><span className={'event-icon ' + (r?.status?.includes('error') ? 'failed' : '')}>{e.cypher ? '⌘' : '↗'}</span><span className="activity-name"><strong>{e.tool || 'Tool call'}</strong><small>{e.agent || 'Unknown agent'} / {e.server} · {projectLabel(e.project,e.project_display_name)}</small></span><span className="event-status">{r?.status?.replaceAll('_',' ') || 'Awaiting response'}<small>{new Date(e.timestamp).toLocaleTimeString()}</small></span></button>; })}{requests.length === 0 && <p className="muted padded">Tool calls will appear here as the collector saves them.</p>}</div></section>
    <section className="details"><div className="panel-heading"><h2>Capture detail</h2><span>Submitted transport evidence</span></div>{detail ? <div className="detail-body"><div className="detail-meta"><span>{detail.server} / {detail.tool}</span><span>{detail.username} · {detail.username_identity_source==='client_reported' ? 'Client-reported identity' : 'OS identity'}</span></div><p className="muted">{response?.duration_ms !== undefined ? `${response.duration_ms.toFixed(1)} ms transport round trip` : 'Response not observed in this window'}{response?.row_count != null ? ` · ${response.row_count} rows reported by tool` : ''}</p>{detail.redacted && <div className="notice">Secrets were redacted in the stored copy. The original MCP bytes were forwarded unchanged.</div>}<h3>Cypher submitted</h3><pre>{detail.cypher || 'No Cypher recognized in this tool’s arguments.'}</pre><h3>Parameters</h3><pre>{JSON.stringify(detail.parameters ?? {}, null, 2)}</pre><details><summary>Full captured request</summary><pre>{JSON.stringify(detail, null, 2)}</pre></details><details><summary>Captured response</summary><pre>{response ? JSON.stringify(response, null, 2) : 'Pending or outside retained event window'}</pre></details><p className="muted">A response confirms transport delivery. Queries generated inside the MCP server require database-side instrumentation.</p></div> : <div className="detail-empty"><span>↖</span><p>Select a tool call to inspect its Cypher, parameters and response.</p></div>}</section></div>
    {!!snapshot.error_history?.length && <details className="error-log" open><summary>Error log · {snapshot.error_history.length} retained incidents</summary>
      <div className="error-log-actions"><button onClick={()=>{void navigator.clipboard.writeText(JSON.stringify(snapshot.error_history,null,2)).then(()=>setCopyStatus('Copied'),()=>setCopyStatus('Copy unavailable; use Download log'));}}>Copy errors</button><button disabled={clearingErrors} onClick={async()=>{
        setClearingErrors(true);
        try {
          const response=await fetch('/api/errors/clear',{method:'POST'});
          if(!response.ok) throw Error('Could not clear the log; try again.');
          const result=await response.json();
          setCopyStatus(result.active ? 'History cleared; active errors retained.' : 'Log cleared.');
        } catch(error) {setCopyStatus((error as Error).message);reportConsoleError('Error log', (error as Error).message);}
        finally {setClearingErrors(false);}
      }}>{clearingErrors ? 'Clearing…' : 'Clear log'}</button><a href="/api/errors/log" download>Download log</a><span role="status">{copyStatus}</span></div>
      <div className="error-log-entries">{snapshot.error_history.map(e=><div key={e.id}><time dateTime={e.first_seen}>{new Date(e.first_seen).toLocaleString()}</time> · {e.active ? 'Retrying' : e.resolved_at ? 'Recovered' : 'Reported'} · {e.source || 'Capture'}<pre>{e.error}{e.file ? `\n${e.file}${e.offset !== undefined ? ` at byte ${e.offset}` : ''}` : ''}</pre></div>)}</div>
    </details>}
    <footer>{snapshot.origin==='aura' ? 'Aura views show replicated capture records, not live connection leases. ' : 'Current connections use a live registration heartbeat. '}History retains up to {snapshot.window.toLocaleString()} events here; the full history remains in Relate. Agent identity is discovered from MCP or explicitly overridden.</footer>
  </main>;
}
