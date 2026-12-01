import type {Snapshot, RecalledQuery, RecalledCode, TextPreview} from './topology-model';

export type RecallBatch = {id: string; timestamp: string; agent?: string; kind: 'Code' | 'Chat'; state: string; queries: RecalledQuery[]; turns: RecalledCode[]};

export function hasPendingCodeRecall(snapshot: Snapshot,agent: string,project: string) {
  return (snapshot.recalls || []).some(receipt=>receipt.context_kind==='Code'
    && (!receipt.finished_at || receipt.state==='running')
    && (!agent || receipt.agent===agent) && (!project || receipt.project===project));
}

export function previewText(preview: TextPreview) {
  return preview.text+(preview.omitted_chars>0?` […${preview.omitted_chars.toLocaleString()} more chars]`:'');
}

export function codeSummary(turns: RecalledCode[]) {
  const sessions=new Set(turns.map(turn=>turn.session_key || (turn.session?`${turn.agent}:${turn.session}`:undefined)).filter(Boolean));
  return `${turns.length} ${turns.length===1?'turn':'turns'} / ${sessions.size} ${sessions.size===1?'session':'sessions'}`;
}

/** Present returned Code snippets newest first without changing recall ranking. */
function newestCodeFirst(turns: RecalledCode[]) {
  const timestamp=(turn: RecalledCode)=>{
    const value=Date.parse(turn.timestamp || '');
    return Number.isNaN(value)?-Infinity:value;
  };
  return [...turns].sort((a,b)=>{
    const first=timestamp(a),second=timestamp(b);
    return first===second?0:second-first;
  });
}

/** Recorded activity timestamps, formatted in the viewer's local timezone. */
export function codeDateRange(turn: RecalledCode) {
  const format=(value?: string)=>{
    if(!value || Number.isNaN(Date.parse(value))) return '';
    return new Date(value).toLocaleString([], {year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short'});
  };
  const first=format(turn.session_first_seen),last=format(turn.session_last_seen);
  if(first && last) return first===last?`recorded ${first}`:`recorded ${first} → ${last}`;
  const timestamp=format(turn.timestamp);
  return timestamp?`turn recorded ${timestamp}`:'dates unavailable';
}

/** Baseline existing receipts; deliver each newly completed recall once. */
export class LiveRecallObserver {
  private initialized=false;
  private seen=new Set<string>();
  observe(snapshot: Snapshot,agent: string,project: string): RecallBatch[] {
    if(snapshot.revision===undefined && !snapshot.recalls?.length) return [];
    const baseline=!this.initialized;
    const batches: RecallBatch[]=[];
    for(const receipt of snapshot.recalls || []) {
      if(!receipt.finished_at || receipt.state==='running'
        || (receipt.context_kind==='Code' && !Array.isArray(receipt.recalled_code))
        || this.seen.has(receipt.id)) continue;
      this.seen.add(receipt.id);
      const hasContent=receipt.context_kind==='Code'?receipt.recalled_code?.length:receipt.recalled_queries?.length;
      if(baseline || !hasContent || receipt.state==='error' || (agent && receipt.agent!==agent) || (project && receipt.project!==project)) continue;
      batches.push({id:receipt.id,timestamp:receipt.finished_at,agent:receipt.agent,kind:receipt.context_kind || 'Chat',state:receipt.state,queries:receipt.recalled_queries || [],turns:newestCodeFirst(receipt.recalled_code || [])});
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
