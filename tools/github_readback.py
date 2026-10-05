#!/usr/bin/env python3
"""Read back only CIX configuration; save sanitized evidence, not credentials."""
import json
from datetime import datetime, timezone
from github_configure import api, ROOT, REPO, ORG, results

evidence = {'timestamp': datetime.now(timezone.utc).isoformat(), 'data': {}}
org = api('GET', 'orgs/' + ORG)
keys = ['login', 'name', 'default_repository_permission', 'two_factor_requirement_enabled',
    'members_can_create_repositories', 'members_can_create_public_repositories',
    'members_can_create_private_repositories', 'members_can_create_pages',
    'members_can_delete_repositories', 'members_can_change_repo_visibility',
    'members_can_invite_outside_collaborators', 'members_can_create_teams',
    'members_can_fork_private_repositories', 'dependency_graph_enabled_for_new_repositories',
    'dependabot_alerts_enabled_for_new_repositories', 'dependabot_security_updates_enabled_for_new_repositories',
    'secret_scanning_enabled_for_new_repositories', 'secret_scanning_push_protection_enabled_for_new_repositories']
evidence['data']['organization'] = {k: org.get(k) for k in keys}
evidence['data']['organization']['plan'] = org.get('plan', {}).get('name')
for name in ('cix', 'cix-operations'):
    repo = api('GET', f'repos/{ORG}/{name}')
    evidence['data'][name] = {k: repo.get(k) for k in (
        'full_name','visibility','private','default_branch','has_issues','has_discussions',
        'has_projects','has_wiki','allow_merge_commit','allow_squash_merge','allow_rebase_merge',
        'allow_auto_merge','delete_branch_on_merge','allow_update_branch','security_and_analysis','archived')}
for suffix in ('/branches?per_page=100', '/rulesets', '/actions/permissions',
    '/actions/permissions/selected-actions', '/actions/permissions/workflow',
    '/actions/permissions/fork-pr-contributor-approval', '/actions/permissions/artifact-and-log-retention',
    '/actions/variables/CIX_DEVELOPMENT_APPROVED', '/private-vulnerability-reporting',
    '/automated-security-fixes', '/vulnerability-alerts', '/code-scanning/default-setup', '/hooks', '/keys'):
    data = api('GET', REPO + suffix)
    # No hook config or deploy key bodies: inventory identity/active status only.
    if suffix in ('/hooks', '/keys') and isinstance(data, list):
        data = [{k: x.get(k) for k in ('id','name','title','active','read_only','created_at')} for x in data]
    evidence['data'][suffix] = data
for rule in evidence['data']['/rulesets'] or []:
    evidence['data']['ruleset-' + str(rule['id'])] = api('GET', REPO + '/rulesets/' + str(rule['id']))
evidence['data']['backup_actions'] = api('GET', f'repos/{ORG}/cix-operations/actions/permissions')
evidence['data']['members_without_2fa'] = [x['login'] for x in api('GET', f'orgs/{ORG}/members?filter=2fa_disabled') or []]
evidence['data']['members_without_secure_2fa'] = [x['login'] for x in api('GET', f'orgs/{ORG}/members?filter=2fa_insecure') or []]
evidence['requests'] = results
ROOT.joinpath('data/github-readback.json').write_text(json.dumps(evidence, indent=2) + '\n')
print('Saved sanitized CIX configuration readback')
