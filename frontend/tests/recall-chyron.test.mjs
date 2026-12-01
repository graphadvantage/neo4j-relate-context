import test from 'node:test';
import assert from 'node:assert/strict';
import {LiveRecallObserver,cypherTokens} from '../src/recall-chyron-model.ts';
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
