"""Explicit, OS-user-scoped Project fallbacks for unattributed capture traffic."""
import hashlib

MEMORY_SOURCES = {'relate-memory-mcp', 'relate-memory', 'memory', 'mcp-server', ''}


def capture_context(event):
    result = dict(event)
    project = result.get('project')
    if isinstance(project, str) and project.strip():
        if result.get('project_origin')=='generated' and project.endswith(':general'):
            result['project_display_name']='relate general chat'
        return result
    username = str(result.get('username') or '').strip()
    if not username:
        raise ValueError('OS username is required for generated project identity')
    account = hashlib.sha256(username.encode()).hexdigest()
    agent = str(result.get('agent') or 'unknown').strip().lower().replace(' ', '-')
    source = str(result.get('server') or '').strip()
    general = source.lower() in MEMORY_SOURCES
    suffix = 'general' if general else 'mcp:'+hashlib.sha256(source.encode()).hexdigest()[:24]
    result.update(project=f'chat:os-user:{account}:{agent}:{suffix}',
                  project_display_name='relate general chat' if general else source,
                  project_origin='generated', project_kind='Project',
                  project_original=project, context_kind='Chat')
    return result
