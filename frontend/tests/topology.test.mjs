import test from 'node:test';
import assert from 'node:assert/strict';
import { topologyView, topologyGraph, projectOptions } from '../src/topology-model.ts';

const now=Date.now();
const route={connection:'current',server:'neo4j-mcp-wam',agent:'claude-desktop',host:'laptop',username:'user',database:'claude-desktop.rl',last_seen:new Date(now).toISOString(),active:true,identity_source:'mcp_client',persisted_offset:100,database_state:'ready',replication:{state:'disabled'}};
const old={id:'old',connection:'closed',server:'neo4j-mcp',host:'laptop',username:'user',kind:'request',timestamp:new Date(now-60000).toISOString()};
const current={...old,id:'current',connection:'current',server:'neo4j-mcp-wam'};
const snapshot={events:[old,current],routes:[route],enterprise:{name:'enterprise-relate-memory',kind:'aura'},replication:{state:'disabled'}};

test('current topology uses live metadata and excludes historical names',()=>{
 const view=topologyView(snapshot,false,'','',now);
 assert.deepEqual(view.events.map(e=>e.server),['neo4j-mcp-wam']);
 assert.equal(view.events[0].agent,'claude-desktop');
 const graph=topologyGraph(view.records,snapshot.enterprise,'disabled');
 assert(graph.boxes.some(n=>n.title==='claude-desktop.rl'));
 assert(graph.boxes.some(n=>n.title==='enterprise-relate-memory' && n.subtitle.includes('Aura instance')));
 assert(!graph.boxes.some(n=>n.title==='neo4j-mcp'));
 assert(graph.edges.some(e=>e.targets[0]==='aura' && e.disabled));
 assert.equal(snapshot.events[1].agent,undefined); // Historical evidence is unchanged.
});
test('history remains available and heartbeat expiry removes a dead connection',()=>{
 assert.equal(topologyView(snapshot,true,'','',now).events.length,2);
 assert.equal(topologyView(snapshot,false,'','',now+21000).records.length,0);
});
test('same-named servers on two agents have distinct database routes',()=>{
 const other={...route,connection:'code',agent:'claude-code',database:'claude-code.rl'};
 const view=topologyView({...snapshot,routes:[route,other]},false,'','',now);
 const graph=topologyGraph(view.records,snapshot.enterprise,'disabled');
 assert.equal(graph.boxes.filter(n=>n.kind==='server').length,2);
 assert.equal(graph.boxes.filter(n=>n.kind==='store').length,2);
});

test('switching MCP servers halts the previous path and activates the new one',()=>{
 const a={...route,connection:'a',server:'wam'};
 const b={...route,connection:'b',server:'counterparty-risk'};
 const events=[{...current,connection:'a',server:'wam',call_id:'call-a',timestamp:new Date(now-1000).toISOString()},
   {...current,id:'next',connection:'b',server:'counterparty-risk',call_id:'call-b',timestamp:new Date(now).toISOString()}];
 const view=topologyView({...snapshot,routes:[a,b],events},false,'','',now);
 const graph=topologyGraph(view.records,snapshot.enterprise,'disabled',now);
 const server=name=>graph.boxes.find(n=>n.kind==='server' && n.title===name).id;
 assert(!graph.edges.some(e=>e.targets[0]===server('wam') && e.active));
 assert(graph.edges.some(e=>e.targets[0]===server('counterparty-risk') && e.active));
});

test('local-write dots use committed events and push dots use actual push receipts',()=>{
 const r={...route,commits:[{id:'commit',call_id:'call',kind:'request',at:new Date(now).toISOString()}],
   replication:{state:'pushing',push_id:'push-1',started_at:new Date(now).toISOString()}};
 const event={...current,call_id:'call',timestamp:new Date(now).toISOString()};
 const view=topologyView({...snapshot,routes:[r],events:[event]},false,'','',now);
 const graph=topologyGraph(view.records,snapshot.enterprise,'pushing',now);
 assert(graph.edges.some(e=>e.targets[0].startsWith('database:') && e.active && e.activityId==='commit'));
 assert(graph.edges.some(e=>e.targets[0]==='aura' && e.active && e.activityId==='push-1'));
});

test('finished calls and old push receipts stop animating when idle',()=>{
 const r={...route,replication:{state:'synced',push_id:'old-push',last_pushed_at:new Date(now-20000).toISOString()}};
 const request={...current,call_id:'call',timestamp:new Date(now-20000).toISOString()};
 const response={...request,id:'response',kind:'response',timestamp:new Date(now-10000).toISOString()};
 const view=topologyView({...snapshot,routes:[r],events:[request,response]},false,'','',now);
 const graph=topologyGraph(view.records,snapshot.enterprise,'synced',now);
 assert(!graph.edges.some(e=>e.active));
});


test('repository paths originate at the host and pass through agent then repository',()=>{
 const r={...route,agent:'claude-code',project:'neo4j-semantic-robot',database:'claude-code.rl'};
 const request={...current,call_id:'repo-call',timestamp:new Date(now).toISOString()};
 const view=topologyView({...snapshot,routes:[r],events:[request]},false,'','',now);
 const graph=topologyGraph(view.records,snapshot.enterprise,'disabled',now);
 const id=kind=>graph.boxes.find(n=>n.kind===kind).id;
 for (const [from,to] of [['host','agent'],['agent','project'],['project','server']]) {
  assert(graph.edges.some(e=>e.sources[0]===id(from) && e.targets[0]===id(to) && e.active));
 }
 assert(!graph.edges.some(e=>e.targets[0]===id('host')));
 assert(!graph.edges.some(e=>e.sources[0]===id('project') && e.targets[0]===id('agent')));
});


test('Desktop inserts one project per named MCP source and animates only the active path',()=>{
 const stored={...route,project:'chat:host:desktop:wam',project_display_name:'neo4j-mcp-wam',project_kind:'Project'};
 const other={...route,connection:'risk',server:'counterparty-risk',project:'chat:host:desktop:risk',project_display_name:'counterparty-risk',project_kind:'Project'};
 const request={...current,call_id:'desktop-call',timestamp:new Date(now).toISOString()};
 const view=topologyView({...snapshot,routes:[stored,other],events:[request]},false,'','',now);
 const graph=topologyGraph(view.records,snapshot.enterprise,'disabled',now);
 const projects=graph.boxes.filter(n=>n.kind==='project');
 assert.deepEqual(projects.map(n=>n.title).sort(),['counterparty-risk','neo4j-mcp-wam']);
 for (const project of projects) {
  const server=graph.boxes.find(n=>n.kind==='server' && n.title===project.title);
  const path=graph.edges.find(e=>e.sources[0]===project.id && e.targets[0]===server.id);
  assert(path);
  assert.equal(!!path.active,project.title==='neo4j-mcp-wam');
 }
 assert(!graph.edges.some(e=>e.sources[0].startsWith('agent:') && e.targets[0].startsWith('server:')));
 assert.equal(stored.project,'chat:host:desktop:wam'); // Labels preserve stored identity.
});

test('Desktop prefers supplied project context over the MCP server name',()=>{
 const r={...route,project:'Risk analysis'};
 const view=topologyView({...snapshot,routes:[r],events:[]},false,'','',now);
 const graph=topologyGraph(view.records,snapshot.enterprise,'disabled',now);
 assert.deepEqual(graph.boxes.filter(n=>n.kind==='project').map(n=>n.title),['Risk analysis']);
 assert(graph.boxes.some(n=>n.kind==='server' && n.title==='neo4j-mcp-wam'));
});


function sharedRepoFixture(agents=['codex','claude-code']) {
 const routes=agents.map(agent=>({...route,connection:agent,agent,project:'shared-repo',server:'memory',database:agent+'.rl'}));
 return {...snapshot,routes,events:[]};
}

test('agents converge on one repository while retaining separate MCP and database paths',()=>{
 const fixture=sharedRepoFixture(['codex','claude-code','another-agent']);
 const view=topologyView(fixture,false,'','',now);
 const graph=topologyGraph(view.records,fixture.enterprise,'disabled',now);
 const repos=graph.boxes.filter(n=>n.kind==='project');
 assert.equal(repos.length,1);assert.equal(repos[0].title,'shared-repo');
 assert.equal(graph.edges.filter(e=>e.targets[0]===repos[0].id).length,3);
 const outgoing=graph.edges.filter(e=>e.sources[0]===repos[0].id);
 assert.equal(outgoing.length,3);
 assert.equal(new Set(outgoing.map(e=>e.actor)).size,3);
 assert.equal(graph.boxes.filter(n=>n.kind==='server').length,3);
 assert.equal(graph.boxes.filter(n=>n.kind==='store').length,3);
});

test('shared repository activity does not activate another agent branch',()=>{
 const fixture=sharedRepoFixture();
 fixture.events=[{...current,id:'codex-call',connection:'codex',call_id:'call-codex',timestamp:new Date(now).toISOString()}];
 const view=topologyView(fixture,false,'','',now);
 const graph=topologyGraph(view.records,fixture.enterprise,'disabled',now);
 const repo=graph.boxes.find(n=>n.kind==='project');
 const outgoing=graph.edges.filter(e=>e.sources[0]===repo.id);
 assert(outgoing.find(e=>e.actor.includes('codex')).active);
 assert(!outgoing.find(e=>e.actor.includes('claude-code')).active);
 // A second concurrent agent lights its own route through the same junction.
 fixture.events.push({...current,id:'code-call',connection:'claude-code',call_id:'call-code',timestamp:new Date(now).toISOString()});
 const concurrent=topologyGraph(topologyView(fixture,false,'','',now).records,fixture.enterprise,'disabled',now);
 assert.equal(concurrent.edges.filter(e=>e.sources[0]===repo.id && e.active).length,2);
 // Completing Codex's call leaves only Claude Code's outgoing branch active.
 fixture.events.push({...fixture.events[0],id:'codex-response',kind:'response'});
 const later=topologyGraph(topologyView(fixture,false,'','',now+4000).records,fixture.enterprise,'disabled',now+4000);
 assert.equal(later.edges.filter(e=>e.sources[0]===repo.id && e.active).length,1);
 assert(later.edges.find(e=>e.sources[0]===repo.id && e.active).actor.includes('claude-code'));
});

test('Desktop projects remain distinct from a matching repository name',()=>{
 const fixture=sharedRepoFixture();
 fixture.routes.push({...route,project:'shared-repo'});
 const graph=topologyGraph(topologyView(fixture,false,'','',now).records,fixture.enterprise,'disabled',now);
 assert.equal(graph.boxes.filter(n=>n.kind==='project' && n.title==='shared-repo').length,2);
});


test('a single agent still fans out to distinct repositories and shared repos filter correctly',()=>{
 const fixture=sharedRepoFixture();
 fixture.routes.push({...fixture.routes[0],connection:'another-repo',project:'unrelated-repo'});
 const graph=topologyGraph(topologyView(fixture,false,'','',now).records,fixture.enterprise,'disabled',now);
 const projects=graph.boxes.filter(n=>n.kind==='project');
 assert.deepEqual(projects.map(n=>n.title).sort(),['shared-repo','unrelated-repo']);
 const codex=graph.boxes.find(n=>n.kind==='agent' && n.title==='codex');
 assert.equal(graph.edges.filter(e=>e.sources[0]===codex.id).length,2);
 const filtered=topologyGraph(topologyView(fixture,false,'claude-code','shared-repo',now).records,fixture.enterprise,'disabled',now);
 assert.equal(filtered.boxes.filter(n=>n.kind==='project').length,1);
 assert.equal(filtered.boxes.filter(n=>n.kind==='agent').length,1);
 assert.equal(filtered.boxes.find(n=>n.kind==='agent').title,'claude-code');
});

test('one reverse recall route per agent aggregates projects without changing capture paths',()=>{
 const fixture=sharedRepoFixture();
 fixture.routes.push({...fixture.routes[0],connection:'second-project',project:'second-repo'});
 const graph=topologyGraph(topologyView(fixture,false,'','',now).records,fixture.enterprise,'disabled',now);
 const recall=graph.edges.filter(e=>e.kind==='recall');
 assert.equal(recall.length,2);
 assert(recall.every(e=>e.sources[0]==='aura' && e.targets[0].startsWith('agent:') && !e.active));
});

test('recall tool calls activate only their agent return path and expire after response',()=>{
 for(const tool of ['recall_context','get_query','get_evidence']) {
  const fixture=sharedRepoFixture();
  const request={...current,id:tool,connection:'codex',server:'memory',kind:'request',tool,arguments:{query:'supplier'},call_id:tool,timestamp:new Date(now).toISOString()};
  fixture.events=[request];
  const make=time=>topologyGraph(topologyView(fixture,false,'','',time).records,fixture.enterprise,'disabled',time);
  const active=make(now).edges.filter(e=>e.kind==='recall' && e.active);
  assert.equal(active.length,1);assert(active[0].actor.includes('codex'));
  fixture.events.push({...request,id:tool+'-response',kind:'response'});
  assert(!make(now+6001).edges.some(e=>e.kind==='recall' && e.active));
 }
});

test('local note recall and ordinary domain tools do not animate enterprise recall',()=>{
 for(const tool of ['recall_context','get_session','read-cypher']) {
  const fixture=sharedRepoFixture();
  fixture.events=[{...current,connection:'codex',tool,call_id:'local',timestamp:new Date(now).toISOString()}];
  const graph=topologyGraph(topologyView(fixture,false,'','',now).records,fixture.enterprise,'disabled',now);
  assert(!graph.edges.some(e=>e.kind==='recall' && e.active));
 }
});

test('canonical Git scopes keep identical repository titles separate by host and owner',()=>{
 const records=['git:github.com/one/backend','git:github.com/two/backend','git:gitlab.com/one/backend']
  .map((project,i)=>({...current,id:'canonical-'+i,connection:'canonical-'+i,agent:'codex',project}));
 const projects=topologyGraph(records,snapshot.enterprise,'disabled',now).boxes.filter(n=>n.kind==='project');
 assert.equal(projects.length,3);
 assert(projects.every(p=>p.title==='backend'));
 assert.equal(new Set(projects.map(p=>p.id)).size,3);
 assert.deepEqual(projects.map(p=>p.subtitle),['Git · github.com/one','Git · github.com/two','Git · gitlab.com/one']);
});

test('Code startup recall and session expansion animate enterprise return paths',async()=>{
 const {isAuraRecall}=await import('../src/topology-model.ts');
 for(const tool of ['recall_context','get_session','get_evidence']) {
  const request={...current,tool,context_kind:'Code'};
  assert.equal(isAuraRecall(request),true);
  assert.equal(isAuraRecall({...request,arguments:{context_kind:'Chat'}}),tool==='get_evidence');
  assert.equal(isAuraRecall({...request,context_kind:undefined,arguments:{context_kind:'Code'}}),true);
 }
});

test('cowork hit totals are durable snapshots filtered by receiving agent and project',async()=>{
 const {savedCoworkRecallHits}=await import('../src/topology-model.ts');
 const fixture={...snapshot,recalls:[],cowork_stats:{state:'ready',groups:[
  {agent:'codex',project:'git:github.com/team/one',hits:4},
  {agent:'claude-code',project:'git:github.com/team/one',hits:2},
  {agent:'codex',project:'git:github.com/team/two',hits:1},
 ]}};
 assert.equal(savedCoworkRecallHits(fixture,'',''),7);
 assert.equal(savedCoworkRecallHits(fixture,'codex',''),5);
 assert.equal(savedCoworkRecallHits(fixture,'','git:github.com/team/one'),6);
 assert.equal(savedCoworkRecallHits(fixture,'codex','git:github.com/team/two'),1);
 assert.equal(savedCoworkRecallHits({...fixture,cowork_stats:{state:'ready',groups:[]}},'',''),0);
 assert.equal(savedCoworkRecallHits({...fixture,cowork_stats:undefined},'',''),null);
 assert.equal(savedCoworkRecallHits({...fixture,cowork_stats:{state:'unavailable',groups:[]}},'',''),null);
});

test('saved counters survive reconnects and are not limited to the visible event window',async()=>{
 const {savedCaptureCounts}=await import('../src/topology-model.ts');
 const previous={...old,id:'query-1',call_id:'call-1',cypher:'RETURN 1',agent:'claude-desktop'};
 const fixture={...snapshot,events:[previous],stats:{groups:[
  {agent:'claude-desktop',project:'wam',requests:30,cyphers:20},
  {agent:'codex',project:'repo',requests:5,cyphers:2},
 ]}};
 assert.equal(topologyView(fixture,false,'','',now).events.length,0);
 assert.deepEqual(savedCaptureCounts(fixture,'',''),{requests:35,cyphers:22});
 assert.deepEqual(savedCaptureCounts({...fixture,events:[]},'claude-desktop','wam'),{requests:30,cyphers:20});
 assert.deepEqual(savedCaptureCounts(fixture,'codex','wam'),{requests:0,cyphers:0});
 assert.deepEqual(savedCaptureCounts({...fixture,stats:undefined},'',''),{requests:1,cyphers:1});
});

test('intent totals count distinct saved intents with originating agent and project filters',async()=>{
 const {savedUserIntentCount}=await import('../src/topology-model.ts');
 const fixture={...snapshot,intent_stats:{state:'ready',groups:[
  {project:'shared',agents:['codex','claude-code'],intents:2},
  {project:'wam',agents:['claude-desktop'],intents:5},
  {project:null,agents:[],intents:1}
 ]}};
 assert.equal(savedUserIntentCount(fixture,'',''),8);
 assert.equal(savedUserIntentCount(fixture,'codex','shared'),2);
 assert.equal(savedUserIntentCount(fixture,'claude-code','shared'),2);
 assert.equal(savedUserIntentCount(fixture,'claude-desktop','wam'),5);
 assert.equal(savedUserIntentCount(fixture,'codex','wam'),0);
 assert.equal(savedUserIntentCount(fixture,'Unspecified','Unspecified'),0);
 assert.equal(savedUserIntentCount({...fixture,intent_stats:{state:'unavailable',groups:[]}},'',''),null);
});

test('memory and host-forwarded Desktop routes share one host, agent, and volume',()=>{
 const desktop={...route,connection:'host-domain',host:'My-MacBook.local',username:'person',
   storage_id:'console:/data/agents/claude-desktop/claude-desktop.rl'};
 const memory={...desktop,connection:'container-memory',server:'relate-memory-mcp',host:'My-MacBook'};
 const graph=topologyGraph(topologyView({...snapshot,routes:[desktop,memory],events:[]},false,'','',now).records,snapshot.enterprise,'disabled',now);
 assert.equal(graph.boxes.filter(n=>n.kind==='host').length,1);
 assert.equal(graph.boxes.filter(n=>n.kind==='agent' && n.title==='claude-desktop').length,1);
 assert.equal(graph.boxes.filter(n=>n.kind==='store' && n.title==='claude-desktop.rl').length,1);
 assert.equal(graph.boxes.filter(n=>n.kind==='server').length,2);
});

test('the same shared volume has one database node even across client hosts',()=>{
 const one={...route,connection:'one',host:'host-a',storage_id:'console:shared-desktop'};
 const two={...one,connection:'two',host:'host-b'};
 const graph=topologyGraph(topologyView({...snapshot,routes:[one,two],events:[]},false,'','',now).records,snapshot.enterprise,'disabled',now);
 assert.equal(graph.boxes.filter(n=>n.kind==='host').length,1);
 assert.equal(graph.boxes.filter(n=>n.kind==='agent').length,1);
 assert.equal(graph.boxes.filter(n=>n.kind==='store').length,1);
 // Native databases with only the same basename remain distinct.
 delete one.storage_id; delete two.storage_id;
 const native=topologyGraph(topologyView({...snapshot,routes:[one,two],events:[]},false,'','',now).records,snapshot.enterprise,'disabled',now);
 assert.equal(native.boxes.filter(n=>n.kind==='store').length,2);
});

test('Aura topology retains recorded remote connections without claiming live heartbeat',()=>{
 const remote={...route,host:'kumar.local',username:'kumarss',connection:'remote',active:false,
   last_seen:new Date(now-86400000).toISOString(),database_state:'recorded',storage_id:'aura:kumar:codex.rl',
   replication:{state:'recorded'}};
 const view=topologyView({...snapshot,origin:'aura',routes:[remote],events:[]},false,'','',now);
 assert.equal(view.records.length,1);
 assert.equal(view.records[0].host,'kumar.local');
 const graph=topologyGraph(view.records,snapshot.enterprise,'recorded',now);
 assert(graph.boxes.some(b=>b.id==='os-user:kumarss'));
 assert(graph.boxes.some(b=>b.kind==='store' && b.subtitle==='Relate · recorded in Aura'));
 assert(!graph.edges.some(e=>e.active));
 assert(graph.edges.some(e=>e.targets[0]==='aura' && !e.disabled));
});

test('all-host Aura topology keeps host and database identities separate',()=>{
 const a={...route,host:'same.local',username:'alice',storage_id:'aura:id-a:codex.rl'};
 const b={...a,host:'SAME',username:'bob',connection:'remote-b',storage_id:'aura:id-b:codex.rl'};
 const view=topologyView({...snapshot,origin:'aura',routes:[a,b],events:[]},false,'','',now);
 const graph=topologyGraph(view.records,snapshot.enterprise,'recorded',now);
 assert.equal(graph.boxes.filter(b=>b.kind==='host').length,2);
 assert.equal(graph.boxes.filter(b=>b.kind==='store').length,2);
});


test('project choices use stored identities and display names without a missing-value option',()=>{
 const rows=[{...route,project:'chat:one',project_display_name:'General chat'},
  {...route,project:'chat:two',project_display_name:'General chat',host:'other'},
  {...route,project:'git:github.com/team/repo',agent:'codex'},
  {...route,project:''},{...route,project:'  '},{...route}];
 const fixture={...snapshot,routes:rows,events:[{...current,project:'archived'}]};
 const options=projectOptions(fixture,false,'');
 assert.equal(options.length,3);
 assert.deepEqual(options.filter(o=>o.value.startsWith('chat:')).map(o=>o.label),
  ['General chat · user / claude-desktop · chat:one','General chat · user / claude-desktop · chat:two']);
 assert.deepEqual(projectOptions(fixture,false,'codex').map(o=>o.value),['git:github.com/team/repo']);
 assert.deepEqual(projectOptions(fixture,true,''),[{value:'archived',label:'archived'}]);
 assert.deepEqual(projectOptions({...fixture,routes:[]},false,''),[]);
});

test('Desktop can display a stored Git repository as a peer of Project',()=>{
 const graph=topologyGraph([{...current,agent:'claude-desktop',project:'git:github.com/team/repo'}],null,'disabled');
 const project=graph.boxes.find(n=>n.kind==='project');
 assert.equal(project.title,'repo');assert.equal(project.subtitle,'Git · github.com/team');
});


test('a generated source and an existing named project remain distinguishable on the same agent',()=>{
 const fixture={...snapshot,routes:[{...route,project:'neo4j-mcp-wam'},
  {...route,project:'chat:source',project_display_name:'neo4j-mcp-wam',project_origin:'generated'}]};
 const options=projectOptions(fixture,false,'');
 assert.equal(options.length,2);
 assert.notEqual(options[0].label,options[1].label);
 assert.deepEqual(new Set(options.map(o=>o.value)),new Set(['neo4j-mcp-wam','chat:source']));
});

test('coverage distinguishes registration-only connections from missing coverage metadata',async()=>{
 const {captureCoverageGaps}=await import('../src/topology-model.ts');
 const routes=[{...route,captured_requests:0},{...route,connection:'idle',captured_requests:0},
 {...route,connection:'used',captured_requests:1},{...route,connection:'unknown'}];
 assert.deepEqual(captureCoverageGaps(routes,'',''),[{identity:'user / claude-desktop',connections:2}]);
 assert.deepEqual(captureCoverageGaps(routes,'codex',''),[]);
});

test('Cypher queries recalled sums occurrences and respects agent/project filters', async()=>{
 const {savedCypherQueriesRecalled}=await import('../src/topology-model.ts');
 const stats={...snapshot,query_recall_stats:{state:'ready',groups:[
  {agent:'codex',project:'repo',queries:4},{agent:'claude-desktop',project:'risk',queries:3},
  {agent:'codex',project:'risk',queries:2}]}};
 assert.equal(savedCypherQueriesRecalled(stats,'',''),9);
 assert.equal(savedCypherQueriesRecalled(stats,'codex',''),6);
 assert.equal(savedCypherQueriesRecalled(stats,'codex','risk'),2);
 assert.equal(savedCypherQueriesRecalled({...stats,query_recall_stats:{state:'unavailable',groups:[]}},'',''),null);
});

test('Queries reused counts repeated executions with agent and project filtering',async()=>{
 const {savedCypherQueriesReused}=await import('../src/topology-model.ts');
 const data={...snapshot,query_reuse_stats:{state:'ready',groups:[
  {agent:'codex',project:'repo',queries:3},{agent:'claude-desktop',project:'risk',queries:2}]}};
 assert.equal(savedCypherQueriesReused(data,'',''),5);
 assert.equal(savedCypherQueriesReused(data,'codex','repo'),3);
 assert.equal(savedCypherQueriesReused(data,'codex','risk'),0);
 assert.equal(savedCypherQueriesReused({...data,query_reuse_stats:{state:'unavailable',groups:[]}},'',''),null);
});

test('Queries adapted counts explicit adaptations independently of exact matches',async()=>{
 const {savedCypherQueriesAdapted}=await import('../src/topology-model.ts');
 const data={...snapshot,query_reuse_stats:{state:'ready',groups:[
  {agent:'codex',project:'repo',queries:4,adapted:2},{agent:'codex',project:'risk',queries:1,adapted:3}]}};
 assert.equal(savedCypherQueriesAdapted(data,'',''),5);
 assert.equal(savedCypherQueriesAdapted(data,'codex','repo'),2);
 assert.equal(savedCypherQueriesAdapted({...data,query_reuse_stats:{state:'unavailable',groups:[]}},'',''),null);
});
