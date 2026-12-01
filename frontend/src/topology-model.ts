import { pushActivityKey, VISIBLE_ACTIVITY_MS, type ActivityTimes } from './activity-observer.ts';
type PushState = {state: string; push_id?: string; started_at?: string; last_pushed_at?: string};
type Commit = {id: string; call_id?: string; kind: string; at: string};
export type CaptureEvent = { id: string; kind: string; timestamp: string; connection: string; host: string; server: string; username: string; agent?: string; project?: string; project_display_name?: string; project_kind?: string; project_origin?: string; context_kind?: 'Chat' | 'Code'; tool?: string; arguments?: Record<string,unknown>; call_id?: string; cypher?: string; parameters?: unknown; status?: string; duration_ms?: number; row_count?: number; redacted?: boolean; response?: unknown; database?: string; storage_id?: string; username_identity_source?: string; identity_source?: string; persisted_offset?: number; database_state?: string; replication?: PushState; client_info?: {name: string}; commits?: Commit[] };
export type RecalledQuery = {id?: string; question?: string | null; cypher: string; source?: string | null};
export type TextPreview = {text: string; omitted_chars: number};
export type RecalledCode = {turn_id?: string; session_key?: string; session?: string; agent?: string; timestamp?: string; session_first_seen?: string; session_last_seen?: string; origin?: string; state?: string; evidence_truncated?: boolean; partial_turn?: boolean; prompt: TextPreview; response: TextPreview};
export type RecallActivity = {context_kind?: 'Code' | 'Chat'; recalled_code?: RecalledCode[]; recalled_queries?: RecalledQuery[]; result_receipt_id?: string; id: string; agent: string; host: string; username?: string; project?: string; tool: string; started_at: string; finished_at?: string; state: string};
export type IntentStatistics = {state: string; groups: {project?: string; agents: string[]; intents: number}[]};
export type Route = { captured_requests?: number; connection: string; server: string; agent: string; host: string; username: string; project?: string; project_display_name?: string; project_kind?: string; project_origin?: string; database: string; storage_id?: string; last_seen: string; active: boolean; identity_source: string; persisted_offset: number; database_state: string; replication: PushState; client_info?: {name: string}; commits?: Commit[] };
export type Diagnostic = {id: string; source?: string; file?: string; offset?: number; error: string; first_seen: string; active: boolean; resolved_at?: string | null};
export type Snapshot = { origin?: 'local' | 'aura'; selected_os_user?: string; os_users?: {id: string; name: string}[]; local_os_user_id?: string | null; os_user_status?: string; os_user_updated_at?: string | null; os_user_revision?: number; revision?: number; events: CaptureEvent[]; recalls?: RecallActivity[]; intent_stats?: IntentStatistics; query_reuse_stats?: {state: string; groups: {agent: string; project: string; queries: number; adapted?: number}[]}; query_recall_stats?: {state: string; groups: {agent: string; project: string; queries: number}[]}; cowork_stats?: {state: string; groups: {agent: string; project: string; hits: number}[]}; stats?: {groups: {agent?: string; project?: string; requests: number; cyphers: number}[]} | null; error_history?: Diagnostic[]; errors: {file: string; error: string; offset: number}[]; window: number; replication: {state: string}; routes?: Route[]; enterprise?: {name: string; kind: string} | null };
export type Box = { id: string; title: string; subtitle: string; kind: string; x?: number; y?: number };
export type Edge = { id: string; sources: string[]; targets: string[]; active?: boolean; activityId?: string; disabled?: boolean; actor?: string; kind?: 'recall'; detail?: string };

export function isAuraRecall(event: CaptureEvent) {
  const tool=event.tool?.split(/__|\//).at(-1)?.split('.').at(-1);
  const code=event.arguments?.context_kind==='Code' ||
    (event.arguments?.context_kind!=='Chat' && event.context_kind==='Code' && !event.arguments?.mcp_source_id);
  if(code && (tool==='recall_context' || tool==='get_session' || tool==='get_evidence')) return event.kind==='request';
  return event.kind==='request' && (tool==='get_query' || tool==='get_evidence' ||
    (tool==='recall_context' && typeof event.arguments?.query==='string' && !!event.arguments.query.trim()));
}

export function projectLabel(project?: string, displayName?: string) {
  return displayName || project || '';
}

export function projectOptions(snapshot: Snapshot, history: boolean, agent: string) {
  const records = history ? snapshot.events : snapshot.routes || [];
  const contexts = new Map<string, {value: string; label: string; host: string; agent: string; origin?: string}>();
  for(const row of records) {
    if(!row.project?.trim() || (agent && (row.agent || 'Unspecified')!==agent)) continue;
    contexts.set(row.project,{value:row.project,label:projectLabel(row.project,row.project_display_name),host:row.username,agent:row.agent || '',origin:row.project_origin});
  }
  const options=[...contexts.values()];
  const qualified=options.map(option=>({...option,label:options.filter(o=>o.label===option.label).length>1
    ? `${option.label} · ${option.host} / ${option.agent}` : option.label}));
  return qualified.map(option=>({value:option.value,label:qualified.filter(o=>o.label===option.label).length>1
    ? `${option.label} · ${option.origin==='generated' ? 'generated project' : option.value}` : option.label}))
    .sort((a,b)=>a.label.localeCompare(b.label));
}

export function topologyView(snapshot: Snapshot, history: boolean, agent: string, project: string, now: number) {
  const matches = (e: {agent?: string; project?: string}) => (!agent || (e.agent || 'Unspecified') === agent) && (!project || e.project === project);
  const routes = snapshot.origin==='aura' ? (snapshot.routes || []) : (snapshot.routes || []).filter(r => r.active && now-Date.parse(r.last_seen) < 20000);
  const current = new Map(routes.map(r => [r.connection, r]));
  const identities = history ? new Map((snapshot.routes || []).map(r => [r.connection, r])) : current;
  const events = snapshot.events.filter(e => history || current.has(e.connection))
    .map(e => ({...e, ...identities.get(e.connection)})).filter(matches);
  const records = history ? events : [
    ...routes.filter(matches).map(r => ({...r, id: r.connection, kind: 'route', timestamp: r.last_seen})), ...events,
  ];
  return { events, records, routes };
}

export function savedCaptureCounts(snapshot: Snapshot, agent: string, project: string, now=Date.now()) {
  if(snapshot.stats) return snapshot.stats.groups
    .filter(group=>(!agent || (group.agent || 'Unspecified')===agent) && (!project || group.project===project))
    .reduce((total,group)=>({requests:total.requests+group.requests,cyphers:total.cyphers+group.cyphers}),{requests:0,cyphers:0});
  const requests=topologyView(snapshot,true,agent,project,now).events.filter(e=>e.kind==='request');
  return {requests:new Set(requests.map(e=>e.id)).size,
    cyphers:new Set(requests.filter(e=>e.cypher).map(e=>e.call_id || e.id)).size};
}

export function savedUserIntentCount(snapshot: Snapshot, agent: string, project: string) {
  if(snapshot.intent_stats?.state!=='ready') return null;
  return snapshot.intent_stats.groups.filter(group=>(!project || group.project===project)
    && (!agent || group.agents.includes(agent) || (agent==='Unspecified' && !group.agents.length)))
    .reduce((total,group)=>total+group.intents,0);
}

export function savedCypherQueriesAdapted(snapshot: Snapshot, agent: string, project: string) {
  if(snapshot.query_reuse_stats?.state!=='ready') return null;
  return snapshot.query_reuse_stats.groups
    .filter(group=>(!agent || group.agent===agent) && (!project || group.project===project))
    .reduce((total,group)=>total+(group.adapted || 0),0);
}

export function savedCypherQueriesReused(snapshot: Snapshot, agent: string, project: string) {
  if(snapshot.query_reuse_stats?.state!=='ready') return null;
  return snapshot.query_reuse_stats.groups
    .filter(group=>(!agent || group.agent===agent) && (!project || group.project===project))
    .reduce((total,group)=>total+group.queries,0);
}

export function savedCypherQueriesRecalled(snapshot: Snapshot, agent: string, project: string) {
  if(snapshot.query_recall_stats?.state!=='ready') return null;
  return snapshot.query_recall_stats.groups
    .filter(group=>(!agent || group.agent===agent) && (!project || group.project===project))
    .reduce((total,group)=>total+group.queries,0);
}

export function savedCoworkRecallHits(snapshot: Snapshot, agent: string, project: string) {
  if(snapshot.cowork_stats?.state!=='ready') return null;
  return snapshot.cowork_stats.groups
    .filter(group=>(!agent || group.agent===agent) && (!project || group.project===project))
    .reduce((total,group)=>total+group.hits,0);
}

export function topologyGraph(records: CaptureEvent[], enterprise: Snapshot['enterprise'], replication: string, now=Date.now(), received?: ActivityTimes, recalls: RecallActivity[]=[]) {
  const boxes = new Map<string, Box>(), edges = new Map<string, Edge>();
  const hostKey = (host: string) => host.replace(/\.local$/i, '').toLowerCase();
  const actorKey = (e: {host: string; username?: string; agent?: string}) => JSON.stringify([e.username || hostKey(e.host),e.agent || '?']);
  const latest = new Map<string,CaptureEvent>();
  const latestRecall = new Map<string,CaptureEvent>();
  const receipts = new Map<string,RecallActivity>();
  for(const activity of recalls) {
    const accounts=[...new Set(records.filter(r=>r.host===activity.host && r.agent===activity.agent).map(r=>r.username))];
    const key=actorKey({...activity,username:activity.username || (accounts.length===1 ? accounts[0] : undefined)}), previous=receipts.get(key);
    if(!previous || Date.parse(activity.started_at)>=Date.parse(previous.started_at)) receipts.set(key,activity);
  }
  for (const e of records) {
    if (e.kind === 'request' && (!latest.has(actorKey(e)) || Date.parse(e.timestamp) >= Date.parse(latest.get(actorKey(e))!.timestamp))) latest.set(actorKey(e),e);
    if(isAuraRecall(e) && (!latestRecall.has(actorKey(e)) || Date.parse(e.timestamp)>=Date.parse(latestRecall.get(actorKey(e))!.timestamp))) latestRecall.set(actorKey(e),e);
  }
  const recent = (at?: string, duration=3000) => !!at && now-Date.parse(at) < duration && now-Date.parse(at) >= -2000;
  const visible = (at: string | undefined, key: string | undefined, duration=3000) => {
    const observed=key ? received?.get(key) : undefined;
    return observed!=null ? recent(new Date(observed).toISOString(), VISIBLE_ACTIVITY_MS) : recent(at,duration);
  };
  function node(id: string, title: string, subtitle: string, kind: string) { boxes.set(id, { id, title, subtitle, kind }); return id; }
  function edge(from: string, to: string, active=false, activityId?: string, disabled=false, actor?: string) {
    const id = JSON.stringify([from, to]);
    const previous=edges.get(id);
    edges.set(id, { id, sources: [from], targets: [to], active: active || previous?.active,
      activityId: active ? activityId : previous?.activityId, disabled, actor });
  }
  const aura = enterprise ? node('aura', enterprise.name, 'Aura instance · ' + (replication === 'synced' ? 'last push confirmed' : replication === 'recorded' ? 'replicated capture records' : replication === 'disabled' ? 'replication disabled' : replication), 'aura') : null;
  for (const event of records) {
    const host = node('os-user:' + event.username, event.username || 'OS user not recorded', 'Host OS User', 'host');
    const agentId = actorKey(event);
    const agent = node('agent:' + agentId, event.agent || event.client_info?.name || 'Historical client', event.identity_source === 'mcp_client' ? 'Discovered from MCP client' : event.agent ? 'Configured agent' : event.client_info ? 'Client needs an agent mapping' : 'Identity not recorded in history', 'agent');
    if(aura) {
      const recall=latestRecall.get(agentId), receipt=receipts.get(agentId);
      let active=false, activityId: string | undefined;
      if(receipt && (!recall || Date.parse(receipt.started_at)>=Date.parse(recall.timestamp))) {
        activityId=receipt.id;
        const key='recall:'+receipt.id+(receipt.finished_at ? ':finished' : '');
        active=receipt.finished_at
          ? !(received?.has(key) && received.get(key)===null) && visible(receipt.finished_at,key,VISIBLE_ACTIVITY_MS)
          : recent(receipt.started_at,600000);
      } else if(recall) {
        activityId=recall.call_id || recall.id;
        const response=records.find(r=>r.kind==='response' && r.call_id===recall.call_id && r.connection===recall.connection);
        active=response ? !(received?.has('event:'+response.id) && received.get('event:'+response.id)===null) && visible(response.timestamp,'event:'+response.id,VISIBLE_ACTIVITY_MS)
          : recent(recall.timestamp,600000);
      }
      const id=JSON.stringify(['recall',aura,agent]);
      edges.set(id,{id,sources:[aura],targets:[agent],active,activityId,actor:agent,kind:'recall',detail:receipt ? `Recall via relate-memory-mcp · ${receipt.tool} · ${receipt.project || 'Project unspecified'} · ${receipt.state}` : recall ? `Recall via ${recall.server} · ${recall.tool} · ${recall.project || 'Project unspecified'}` : 'Recall via relate-memory-mcp'});
    }
    const server = node('server:' + JSON.stringify([agentId, event.server]), event.server, 'MCP server · observed transport', 'server');
    const database = event.database;
    const persisted = !!event.persisted_offset;
    const destination = database ? node('database:' + (event.storage_id || JSON.stringify([hostKey(event.host), database])), database,
      event.database_state === 'recorded' ? 'Relate · recorded in Aura' : event.database_state === 'error' ? 'Relate · bootstrap error' : event.database_state === 'retrying' ? 'Relate · write retry pending' : persisted ? 'Relate database · locally saved' : 'Relate database · opening', 'store')
      : event.database_state ? node('unresolved:'+agentId, 'Awaiting agent identity', 'Database routing pending', 'store')
      : node('legacy-index', 'capture.rl', 'Legacy capture index', 'store');
    const call=latest.get(agentId);
    const response=call && records.find(r=>r.kind==='response' && r.call_id===call.call_id && r.connection===call.connection);
    const current=!!call && call.server===event.server && call.project===event.project;
    const inFlight=!!call && (!response ? now-(received?.get('event:'+call.id) ?? Date.parse(call.timestamp))<600000 : visible(response.timestamp,'event:'+response.id));
    const active=current && inFlight;
    const callId=call?.call_id || call?.id;
    edge(host, agent, active, callId, false, agent);
    const desktop = event.agent === 'claude-desktop';
    const projectName = event.project;
    const repository=!!projectName && (event.project_kind==='Repo' || projectName.startsWith('git:') || projectName.startsWith('git-local:') || (!desktop && event.context_kind==='Code'));
    if (projectName) {
      let title=projectLabel(projectName,event.project_display_name);
      let subtitle = repository ? 'Repo · Git repository' : 'Project · '+(event.project_origin==='generated' ? 'Generated context' : 'Project Name');
      if(repository && projectName.startsWith('git:')) {
        const identity=projectName.slice(4), slash=identity.lastIndexOf('/');
        title=identity.slice(slash+1);
        subtitle='Git · '+identity.slice(0,slash);
      } else if(repository && projectName.startsWith('git-local:')) {
        title='Local repository';
        subtitle='Git identity · '+projectName.slice(10,22);
      }
      const projectKey = repository || !desktop ? ['repository', projectName] : [agentId, projectName];
      const project = node('project:' + JSON.stringify(projectKey), title, subtitle, 'project');
      edge(agent, project, active, callId, false, agent);
      edge(project, server, active, callId, false, agent);
    } else {
      edge(agent, server, active, callId, false, agent);
    }
    const commit=current && callId ? event.commits?.filter(c=>c.call_id===callId).at(-1) : undefined;
    const commitObserved=commit ? received?.get('commit:'+commit.id) : undefined;
    const requestObserved=call ? received?.get('event:'+call.id) : undefined;
    const localVisible=commit && (commitObserved!=null || requestObserved!=null
      ? recent(new Date(Math.max(commitObserved ?? -Infinity,requestObserved ?? -Infinity)).toISOString(),VISIBLE_ACTIVITY_MS)
      : recent(commit.at));
    edge(server, destination, !!localVisible, commit?.id, false, agent);
    if (aura && database) {
      const push=event.replication;
      const pushing=push?.state==='pushing' || (push?.state==='synced' && visible(push.last_pushed_at,pushActivityKey(event),4000));
      edge(destination, aura, pushing, push?.push_id, push?.state!=='synced' && push?.state!=='recorded', agent);
    }
  }
  return { boxes: [...boxes.values()], edges: [...edges.values()] };
}


export function captureCoverageGaps(routes: Route[], agent: string, project: string) {
  const groups=new Map<string,number>();
  for(const route of routes) {
    if(route.captured_requests!==0 || (agent && route.agent!==agent) || (project && route.project!==project)) continue;
    const key=`${route.username} / ${route.agent}`;
    groups.set(key,(groups.get(key) || 0)+1);
  }
  return [...groups].map(([identity,connections])=>({identity,connections}));
}
