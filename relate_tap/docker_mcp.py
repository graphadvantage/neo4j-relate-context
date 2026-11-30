"""Launch a tapped MCP connection in the running Docker runtime."""
import argparse
import hashlib
import json
import os
import socket
import time
import sys

from .bootstrap import canonical_agent
from .project_identity import origin_key


def host_project(environ=None):
    env = os.environ if environ is None else environ
    origin = env.get('RELATE_TAP_CLIENT_ORIGIN', '').strip()
    common = env.get('RELATE_TAP_CLIENT_GIT_DIR', '').strip()
    if not common:
        return None
    if origin:
        try:
            key = origin_key(origin, env.get('RELATE_TAP_CLIENT_CWD'))
            if key.startswith('git:'):
                return key
        except (ValueError, UnicodeError):
            pass
    username = env.get('RELATE_TAP_CLIENT_USERNAME', '').strip()
    if not username:
        # Without an OS user identity, two checkouts sharing a git-dir path would hash
        # to the same key and cross-contaminate memory; refuse an ambiguous identity.
        return None
    return 'git-local:' + hashlib.sha256(json.dumps([username, common]).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['memory', 'server'])
    parser.add_argument('--agent', type=canonical_agent, required=True)
    parser.add_argument('--name')
    parser.add_argument('--project')
    # Separate the child command first, so mode options are parsed normally.
    argv = sys.argv[1:]
    marker = argv.index('--') if '--' in argv else len(argv)
    args = parser.parse_args(argv[:marker])
    command = argv[marker+1:] if marker < len(argv) else []
    if args.mode == 'server' and not command:
        parser.error('Supply an explicit container command; neo4j-mcp is installed on the host')
    # A Docker exec can arrive while the container entrypoint is still upgrading.
    deadline = time.monotonic() + 45
    while True:
        try:
            with socket.create_connection(('127.0.0.1', 8080), timeout=1):
                break
        except OSError:
            if time.monotonic() >= deadline:
                parser.error('Docker console is not ready; inspect docker compose logs')
            time.sleep(0.2)
    project = args.project or (host_project() if args.agent != 'claude-desktop' else None)
    kind = 'Code' if project and args.agent != 'claude-desktop' and not args.project else None
    os.environ['RELATE_TAP_WRITER'] = 'console'
    os.environ['RELATE_TAP_MANAGED_AURA'] = '1'
    tap = ['relate-tap', '--name', args.name or ('relate-memory-mcp' if args.mode=='memory' else 'mcp-server'), '--agent', args.agent]
    if project:
        tap += ['--project', project]
    if kind:
        tap += ['--context-kind',kind]
        os.environ['RELATE_TAP_HOST_PROJECT'] = project
        os.environ['RELATE_TAP_HOST_CONTEXT_KIND'] = kind
    if args.mode == 'memory':
        child = ['relate-tap', 'memory-server', '--agent', args.agent]
        # Do not use /app as a project when no host repository was supplied.
        child += ['--project', project] if project else ['--no-project-discovery']
    else:
        child = command
    os.chdir('/')
    os.execvp(tap[0], tap + ['--'] + child)


if __name__ == '__main__':
    main()
