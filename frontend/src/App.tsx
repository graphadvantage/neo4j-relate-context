import { loadGraphStyles, saveGraphStyles } from './playground-style-storage';
import type { GraphStyleRule } from '@neo4j-ndl/react-graph';
import { PlaygroundSidebar } from './PlaygroundSidebar';
import { defaultQueries } from './playground-schema';
import { useEffect, useRef, useState } from 'react';
import { QueryWorkspace } from '../vendor/relate-web/components/QueryWorkspace';
import type { ScriptRun } from '../vendor/relate-web/lib/engine';
import { engine } from '../vendor/relate-web/lib/engine';
import { Topology, type Snapshot } from './Topology';
import { reportConsoleError, flushConsoleErrors } from './diagnostics';

type Source = { id: string; name: string; kind: string };
const initial = defaultQueries[0].query;
const sourceNames:Record<string,string>={'enterprise-relate-memory':'enterprise-relate-memory','codex.rl':'codex.rl','claude-code.rl':'claude-code','claude-desktop.rl':'claude-desktop','capture':'tap capture.rl'};
const sourceOrder=['enterprise-relate-memory','codex.rl','claude-code.rl','claude-desktop.rl'];
const sourceKey=(s:Source)=>s.id==='enterprise-relate-memory'||s.id==='capture'?s.id:s.name;
const sourceRank=(s:Source)=>s.id==='capture'?Number.MAX_SAFE_INTEGER:sourceOrder.includes(sourceKey(s))?sourceOrder.indexOf(sourceKey(s)):sourceOrder.length;
export function App() {
  const [tab, setTab] = useState('topology');
  const [osUser, setOsUser] = useState('local');
  const [snapshot, setSnapshot] = useState<Snapshot>({ events: [], errors: [], window: 1000, replication: { state: 'disabled' } });
  const [live, setLive] = useState(false);
  const [sources, setSources] = useState<Source[]>([]);
  const [source, setSource] = useState('enterprise-relate-memory');
  const [query, setQuery] = useState(initial), [params, setParams] = useState('{}');
  const [run, setRun] = useState<ScriptRun | null>(null), [error, setError] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState<number | null>(null), [running, setRunning] = useState(false);
  const [view, setView] = useState<'graph'|'table'|'json'>('graph');
  const [history, setHistory] = useState<string[]>([]), [truncated, setTruncated] = useState(false);
  const [timings, setTimings] = useState<unknown>(null);
  const [styleRules,setStyleRules]=useState<GraphStyleRule[]>(()=>loadGraphStyles());
  const generation = useRef(0);
  useEffect(() => {
    const refresh = () => fetch('/api/sources').then(async r => { if (!r.ok) throw Error('Cannot load sources'); const inventory:Source[]=await r.json(); setSources(inventory.sort((a,b)=>sourceRank(a)-sourceRank(b)||a.name.localeCompare(b.name))); }).catch(e => {setError(e.message); reportConsoleError('Source inventory', e.message);});
    void refresh();
    const timer = window.setInterval(refresh, 5000);
    setLive(false);
    let canceled = false;
    const feed = new EventSource('/api/events?os_user='+encodeURIComponent(osUser));
    feed.onmessage = e => {
      if(canceled) return;
      try {setSnapshot(JSON.parse(e.data));setLive(true);void flushConsoleErrors();}
      catch {reportConsoleError('Live topology', 'Invalid event-stream snapshot');}
    };
    feed.onerror = () => {setLive(false);reportConsoleError('Live topology', 'Collector connection interrupted; reconnecting.');};
    return () => { canceled = true; feed.close(); window.clearInterval(timer); };
  }, [osUser]);
  useEffect(()=>{
    const selected=sources.find(s=>s.id===source);
    if(selected) {engine.source=source;engine.kind=selected.kind;}
    else if(sources.length) changeSource(sources[0].id);
  },[source,sources]);
  function changeSource(id: string) {
    generation.current++;
    engine.source = id; engine.kind = sources.find(s => s.id === id)?.kind ?? 'relate';
    setSource(id); setRun(null); setError(null); setElapsed(null); setRunning(false); setTimings(null); setTruncated(false);
  }
  function changeStyles(rules:GraphStyleRule[]) {
    setStyleRules(rules);
    saveGraphStyles(rules);
  }
  async function execute(text: string) {
    const current = ++generation.current;
    setRunning(true); setError(null); setQuery(text); setRun(null); setTruncated(false); setTimings(null);
    try {
      const result = await engine.execute(text, params, source);
      if (current !== generation.current) return;
      setRun({ last: result, stats: result.stats, statements: 1 }); setElapsed(result.elapsed_ms);
      setTruncated(result.truncated); setTimings(result.timings ?? null);
      setHistory(h => [text, ...h.filter(x => x !== text)].slice(0, 50));
    } catch (e) { if (current === generation.current) {setError((e as Error).message);reportConsoleError('Playground query', (e as Error).message);} }
    finally { if (current === generation.current) setRunning(false); }
  }
  return <div className="console">
    <header>
      <div className="brand"><a href="https://relatedb.ai" target="_blank" rel="noopener noreferrer" title="Visit relatedb.ai (opens in a new window)">relatedb.ai</a><span> / enterprise memory</span></div>
      <div className="console-links" aria-label="Project links">
        <a className="github-link" href="https://github.com/graphadvantage/neo4j-relate-context" target="_blank" rel="noopener noreferrer" aria-label="View neo4j-relate-context on GitHub" title="View repository on GitHub">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 .5a12 12 0 0 0-3.793 23.385c.6.111.82-.261.82-.577 0-.285-.011-1.04-.017-2.04-3.338.725-4.043-1.61-4.043-1.61-.546-1.386-1.333-1.755-1.333-1.755-1.09-.745.083-.73.083-.73 1.205.085 1.839 1.237 1.839 1.237 1.07 1.834 2.807 1.304 3.492.997.108-.775.419-1.305.762-1.605-2.665-.303-5.467-1.333-5.467-5.931 0-1.31.469-2.381 1.236-3.221-.124-.303-.535-1.524.117-3.176 0 0 1.008-.323 3.301 1.23a11.52 11.52 0 0 1 6.006 0c2.291-1.553 3.297-1.23 3.297-1.23.654 1.652.243 2.873.119 3.176.77.84 1.235 1.911 1.235 3.221 0 4.61-2.807 5.625-5.479 5.922.43.372.823 1.102.823 2.222 0 1.606-.015 2.901-.015 3.293 0 .319.216.694.825.576A12.001 12.001 0 0 0 12 .5Z"/></svg>
        </a>
        <a href="https://github.com/graphadvantage/neo4j-relate-context/releases" target="_blank" rel="noopener noreferrer" title="View releases on GitHub">v 0.1</a>
      </div>
      <span className={'live ' + (live ? 'online' : '')}><i/>{live ? 'Collector connected' : 'Reconnecting to collector'}</span>
    </header>
    <nav aria-label="Console views"><button aria-selected={tab === 'topology'} onClick={() => setTab('topology')}>01 <span>Live topology</span></button><button aria-selected={tab === 'playground'} onClick={() => setTab('playground')}>02 <span>Playground</span></button><span className="nav-note">MCP → Relate → Aura</span></nav>
    {tab === 'topology' ? <Topology key={osUser} snapshot={snapshot} osUser={osUser} onOSUserChange={value=>{setOsUser(value);setSnapshot(previous=>({events:[],errors:[],window:1000,replication:{state:'loading'},origin:value==='local' ? 'local' : 'aura',os_user_status:'loading',selected_os_user:value,os_users:previous.os_users,local_os_user_id:previous.local_os_user_id}));}} /> : <main className="playground">
      <div className="section-heading"><div><div className="eyebrow">EXPLORE THE CAPTURE</div><h1>Query your context.</h1><p>Relate playground · persistent local graphs and enterprise Aura.</p></div>
      <label>Source<select aria-label="Database source" value={source} onChange={e => changeSource(e.target.value)}>{sources.map(s => <option key={s.id} value={s.id}>{sourceNames[sourceKey(s)] ?? s.name} • {s.kind}</option>)}</select></label></div>
      <div className="query-presets">{defaultQueries.map(preset => <button key={preset.name} onClick={() => setQuery(preset.query)}>{preset.name}</button>)}<span>Read only · one statement · 1,000 records maximum</span></div>
      <details className="parameters"><summary>Query parameters</summary><textarea aria-label="Query parameters JSON" value={params} onChange={e => setParams(e.target.value)} spellCheck={false}/></details>
      {error && !run && <div className="notice error" role="alert">{error}</div>}
      {truncated && <div className="notice">Result limited to 1,000 records. Add filters or a smaller LIMIT.</div>}
      <div className="playground-layout"><PlaygroundSidebar styleRules={styleRules} key={source} source={source} ready={sources.some(s=>s.id===source)} onQuery={setQuery} onStyles={changeStyles}/><div className="workspace"><QueryWorkspace query={query} onQueryChange={setQuery} onRun={execute} engineReady={sources.length > 0} running={running} tab={view} onTabChange={setView} run={run} error={null} elapsed={elapsed} paramsNote={null} history={history} styleRules={styleRules}/></div></div>
      {timings !== null && <details className="parameters"><summary>Relate query timings (not model telemetry)</summary><pre>{JSON.stringify(timings, null, 2)}</pre></details>}
      <footer>Adapted from the <a href="https://github.com/relatedb/relate-web" target="_blank" rel="noreferrer">Relate web playground</a> · Apache 2.0</footer>
    </main>}
  </div>;
}
