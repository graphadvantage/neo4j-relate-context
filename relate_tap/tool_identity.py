"""Canonical analytics names without changing submitted tool names or IDs."""


def tool_identity(name, mcp_source_id=None):
    raw=name if isinstance(name,str) else ''
    qualified=raw.removeprefix('mcp__')
    separator=next((value for value in ('__','/','.') if value in qualified),None)
    parts=qualified.split(separator) if separator else [qualified]
    return {'canonical_name':parts[-1] or raw,
            'mcp_source_id':mcp_source_id or (parts[-2] if len(parts)>1 else None)}
