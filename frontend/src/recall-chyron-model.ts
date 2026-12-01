import type {Snapshot, RecalledQuery} from './topology-model';

export type RecallBatch = {id: string; timestamp: string; agent?: string; queries: RecalledQuery[]};

/** Baseline existing receipts; deliver each newly completed recall once. */
export class LiveRecallObserver {
  private initialized=false;
  private seen=new Set<string>();
  observe(snapshot: Snapshot,agent: string,project: string): RecallBatch[] {
    if(snapshot.revision===undefined && !snapshot.recalls?.length) return [];
    const baseline=!this.initialized;
    const batches: RecallBatch[]=[];
    for(const receipt of snapshot.recalls || []) {
      if(!receipt.finished_at || this.seen.has(receipt.id)) continue;
      this.seen.add(receipt.id);
      if(baseline || !receipt.recalled_queries?.length || (agent && receipt.agent!==agent) || (project && receipt.project!==project)) continue;
      batches.push({id:receipt.id,timestamp:receipt.finished_at,agent:receipt.agent,queries:receipt.recalled_queries});
    }
    this.initialized=true;
    return batches.sort((a,b)=>Date.parse(a.timestamp)-Date.parse(b.timestamp));
  }
}

// Tokenize for display only; preserve text and never interpret it as markup.
export function cypherTokens(text: string) {
  const tokens=text.match(/'(?:\\.|''|[^'\\])*'|"(?:\\.|""|[^"\\])*"|`(?:``|[^`])*`|\$[A-Za-z_]\w*|\b(?:OPTIONAL|MATCH|WHERE|RETURN|WITH|AS|DISTINCT|COLLECT|ORDER|BY|LIMIT|UNWIND|CALL|YIELD|AND|OR|NOT|IS|NULL|CASE|WHEN|THEN|ELSE|END|CREATE|MERGE|SET|DELETE|DETACH|ASC|DESC|IN|TRUE|FALSE)\b|\b\d+(?:\.\d+)?\b|[\s\S]/gi) || [];
  const output: {text: string; kind: string}[]=[];
  for(const text of tokens) {
    const kind=/^["'`]/.test(text)?'literal':text.startsWith('$')?'parameter':/^\d/.test(text)?'number':/^[A-Za-z]{2,}$/.test(text)?'keyword':'plain';
    const previous=output.at(-1);
    if(kind==='plain' && previous?.kind==='plain') previous.text+=text;
    else output.push({text,kind});
  }
  return output;
}
