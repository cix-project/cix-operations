#!/usr/bin/env python3
"""Apply the authorized CIX scaffold settings with the existing admin OAuth login.

Never uses or changes the rejected environment PAT. No token material is read or
printed. Scope is fixed to cix-project; settings are recorded as applied only on
successful API response. Readback is separate evidence.
"""
import json
import os
from pathlib import Path
import subprocess
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
PREP = Path('/home/user/src/cix-github-preparation/configuration')
ORG = 'cix-project'
REPO = f'repos/{ORG}/cix'
env = dict(os.environ)
env.pop('GH_TOKEN', None)
env.pop('GITHUB_TOKEN', None)
results = []

def api(method, endpoint, payload=None, allow_empty=False):
    if not (endpoint == f'orgs/{ORG}' or endpoint.startswith(f'orgs/{ORG}/')
            or endpoint.startswith(f'repos/{ORG}/')):
        raise ValueError('outside CIX scope')
    args = ['gh', 'api', '--method', method, endpoint]
    if payload is not None:
        args += ['--input', '-']
    p = subprocess.run(args, input=json.dumps(payload) if payload is not None else None,
                       text=True, capture_output=True, env=env, timeout=45)
    data = None
    if p.stdout.strip():
        try: data = json.loads(p.stdout)
        except ValueError: data = p.stdout[:500]
    item = {'method': method, 'endpoint': endpoint, 'success': p.returncode == 0}
    if p.returncode:
        item['error'] = p.stderr[:1500]
    results.append(item)
    print(json.dumps(item), flush=True)
    return data if p.returncode == 0 else None

def payload(name):
    return json.loads((PREP / name).read_text())

def main():
    api('PATCH', f'orgs/{ORG}', payload('organization.json'))
    repository = payload('repository.json')
    for key in ('name', 'private', 'auto_init'):
        repository.pop(key, None)
    api('PATCH', REPO, repository)
    # Activation gate precedes any workflow import.
    current = api('GET', REPO + '/actions/variables/CIX_DEVELOPMENT_APPROVED')
    method = 'PATCH' if isinstance(current, dict) and 'value' in current else 'POST'
    endpoint = REPO + '/actions/variables' + ('/CIX_DEVELOPMENT_APPROVED' if method == 'PATCH' else '')
    api(method, endpoint, {'name': 'CIX_DEVELOPMENT_APPROVED', 'value': 'false'})
    for name, suffix in (
        ('actions.json', '/actions/permissions'),
        ('allowed-actions.json', '/actions/permissions/selected-actions'),
        ('workflow-permissions.json', '/actions/permissions/workflow'),
        ('fork-approval.json', '/actions/permissions/fork-pr-contributor-approval'),
        ('artifact-retention.json', '/actions/permissions/artifact-and-log-retention')):
        api('PUT', REPO + suffix, payload(name))
    for suffix in ('/private-vulnerability-reporting', '/vulnerability-alerts', '/automated-security-fixes'):
        api('PUT', REPO + suffix)
    security = payload('repository-security.json')['security_and_analysis']
    # Separate optional controls: a plan-limited field cannot discard core controls.
    for key, value in security.items():
        api('PATCH', REPO, {'security_and_analysis': {key: value}})
    existing = api('GET', REPO + '/labels?per_page=100') or []
    known = {x['name'] for x in existing}
    from urllib.parse import quote
    for label in payload('labels.json'):
        name = label['name']
        api('PATCH' if name in known else 'POST', REPO + '/labels' + ('/' + quote(name, safe='') if name in known else ''), label)
    backup = api('GET', f'repos/{ORG}/cix-operations')
    if not backup:
        api('POST', f'orgs/{ORG}/repos', {'name': 'cix-operations', 'private': True, 'auto_init': True,
            'description': 'Private CIX operating configuration and recovery records. No credentials.',
            'has_issues': False, 'has_wiki': False, 'has_projects': False})
    api('PUT', f'repos/{ORG}/cix-operations/actions/permissions', {'enabled': False})
    ROOT.joinpath('data/github-configuration-actions.json').write_text(json.dumps({
        'timestamp': datetime.now(timezone.utc).isoformat(), 'actions': results}, indent=2) + '\n')

if __name__ == '__main__':
    main()
