import test from 'node:test';
import assert from 'node:assert/strict';
import {LiveRecallObserver,hasPendingCodeRecall,cypherTokens,previewText,codeSummary,codeDateRange} from '../src/recall-chyron-model.ts';
const query={id:'query-id',cypher:'MATCH (n) RETURN n',question:'Who advises the trust?',source:'risk-mcp'};
const receipt=(id,extra={})=>({id,agent:'claude-desktop',project:'risk',finished_at:'2026-11-30T20:00:00Z',recalled_queries:[query,query],...extra});

test('prior receipts and placeholder snapshots are not replayed',()=>{
 const observer=new LiveRecallObserver();
 assert.deepEqual(observer.observe({events:[]},'',''),[]);
 assert.deepEqual(observer.observe({revision:1,recalls:[receipt('prior')]},'',''),[]);
 assert.deepEqual(observer.observe({revision:2,recalls:[receipt('prior')]},'',''),[]);
});
test('new completions appear once, preserve repeated queries and queue in order',()=>{
 const observer=new LiveRecallObserver();
 observer.observe({revision:1,recalls:[]},'','');
 const data={revision:2,recalls:[receipt('later',{finished_at:'2026-11-30T20:01:00Z'}),receipt('first')]};
 const batches=observer.observe(data,'','');
 assert.deepEqual(batches.map(b=>b.id),['first','later']);
 assert.equal(batches[0].queries.length,2);
 assert.deepEqual(observer.observe(data,'',''),[]);
});
test('an in-flight recall present at startup can finish live, respecting filters',()=>{
 const observer=new LiveRecallObserver();
 observer.observe({revision:1,recalls:[receipt('running',{finished_at:undefined})]},'claude-desktop','risk');
 const batches=observer.observe({revision:2,recalls:[receipt('running'),receipt('other',{agent:'codex'}),receipt('other-project',{project:'other'})]},'claude-desktop','risk');
 assert.deepEqual(batches.map(b=>b.id),['running']);
});
test('syntax tokens preserve literal content without interpreting markup',()=>{
 const text="MATCH (n) WHERE n.name = '<script>RETURN 1</script>' RETURN $name, 42";
 const tokens=cypherTokens(text);
 assert.equal(tokens.map(t=>t.text).join(''),text);
 assert(tokens.some(t=>t.kind==='literal' && t.text.includes('<script>')));
 assert(tokens.some(t=>t.kind==='parameter' && t.text==='$name'));
});

const turn={turn_id:'turn-1',agent:'claude-code',session_key:'source-session',session:'source',
 prompt:{text:'<script>literal text</script>',omitted_chars:12},response:{text:'Returned context',omitted_chars:0},
 session_first_seen:'2026-11-27T10:00:00Z',session_last_seen:'2026-11-28T11:00:00Z'};

test('Code completions preserve provenance and do not require Cypher',()=>{
 const observer=new LiveRecallObserver();
 observer.observe({revision:1,recalls:[]},'','');
 const code=receipt('code',{context_kind:'Code',agent:'codex',project:'repo',recalled_queries:undefined,recalled_code:[turn]});
 const data={revision:2,recalls:[code]};
 assert.deepEqual(observer.observe(data,'claude-code','repo'),[]);
 const other=new LiveRecallObserver();
 other.observe({revision:1,recalls:[]},'','');
 const batches=other.observe(data,'codex','repo');
 assert.equal(batches[0].kind,'Code');
 assert.equal(batches[0].turns[0].agent,'claude-code');
 assert.deepEqual(batches[0].queries,[]);
 assert.deepEqual(other.observe(data,'codex','repo'),[]);
});

test('Code chyron shows newest snippets first without changing the recall response',()=>{
 const observer=new LiveRecallObserver();
 observer.observe({revision:1,recalls:[]},'','');
 const snippets=[
  {...turn,turn_id:'old',timestamp:'2026-11-28T11:00:00Z',session_last_seen:'2026-12-01T12:00:00Z'},
  {...turn,turn_id:'pending',timestamp:'2026-11-30T12:00:00Z',state:'pending_replication'},
  {...turn,turn_id:'newest',timestamp:'2026-11-30T08:00:00-08:00'},
  {...turn,turn_id:'same-time',timestamp:'2026-11-30T16:00:00Z'},
 ];
 const code=receipt('code',{context_kind:'Code',recalled_code:snippets});
 const [batch]=observer.observe({revision:2,recalls:[code]},'','');
 assert.deepEqual(batch.turns.map(t=>t.turn_id),['newest','same-time','pending','old']);
 assert.deepEqual(code.recalled_code.map(t=>t.turn_id),['old','pending','newest','same-time']);
 assert.equal(batch.turns[2].state,'pending_replication');
});

test('Code chyron keeps undated snippets last in their original order',()=>{
 const observer=new LiveRecallObserver();
 observer.observe({revision:1,recalls:[]},'','');
 const code=receipt('code',{context_kind:'Code',recalled_code:[
  {...turn,turn_id:'missing'},
  {...turn,turn_id:'invalid',timestamp:'invalid'},
  {...turn,turn_id:'dated',timestamp:'2026-11-30T16:00:00Z'},
 ]});
 const [batch]=observer.observe({revision:2,recalls:[code]},'','');
 assert.deepEqual(batch.turns.map(t=>t.turn_id),['dated','missing','invalid']);
});

test('empty Code recalls never enter the ticker, regardless of result state',()=>{
 const observer=new LiveRecallObserver();
 observer.observe({revision:1,recalls:[]},'','');
 const code=(id,state)=>receipt(id,{context_kind:'Code',state,recalled_queries:undefined,recalled_code:[]});
 const snapshot={revision:2,recalls:[code('empty','empty'),code('ready','ready'),code('degraded','degraded'),code('pending','pending_replication'),code('failed','error')]};
 assert.deepEqual(observer.observe(snapshot,'',''),[]);
 assert.deepEqual(observer.observe(snapshot,'',''),[]);
});

test('Code recalls wait for completion and returned turns before entering the ticker',()=>{
 const observer=new LiveRecallObserver();
 observer.observe({revision:1,recalls:[]},'','');
 const code=receipt('code',{context_kind:'Code',state:'running',recalled_queries:undefined,recalled_code:[]});
 assert.deepEqual(observer.observe({revision:2,recalls:[code]},'',''),[]);
 assert.deepEqual(observer.observe({revision:3,recalls:[{...code,state:'ready',recalled_code:undefined}]},'',''),[]);
 const batches=observer.observe({revision:4,recalls:[{...code,state:'ready',recalled_code:[turn]}]},'','');
 assert.equal(batches.length,1);
 assert.deepEqual(batches[0].turns,[turn]);
});

test('pending Code recall suppresses stale empty results only in the selected scope',()=>{
 const running=receipt('running',{context_kind:'Code',state:'running',finished_at:undefined});
 const snapshot={revision:1,recalls:[running]};
 assert.equal(hasPendingCodeRecall(snapshot,'claude-desktop','risk'),true);
 assert.equal(hasPendingCodeRecall(snapshot,'codex','risk'),false);
 assert.equal(hasPendingCodeRecall(snapshot,'claude-desktop','other'),false);
 assert.equal(hasPendingCodeRecall({recalls:[{...running,state:'ready',finished_at:'2026-11-30T20:00:00Z',recalled_code:[]}]},'',''),false);
});

test('preview suffixes describe hidden characters and dates describe recorded activity',()=>{
 assert.equal(previewText(turn.prompt),'<script>literal text</script> […12 more chars]');
 assert.equal(previewText(turn.response),'Returned context');
 assert.equal(codeSummary([turn,{...turn,turn_id:'turn-2'},{...turn,turn_id:'turn-3',session_key:'another'}]),'3 turns / 2 sessions');
 assert.match(codeDateRange(turn),/^recorded .+ → .+/);
 assert.equal(codeDateRange({...turn,session_first_seen:undefined,session_last_seen:undefined}),'dates unavailable');
 assert.match(codeDateRange({timestamp:'2026-11-28T11:00:00Z'}),/^turn recorded /);
 assert.equal(codeDateRange({timestamp:'invalid'}),'dates unavailable');
});
