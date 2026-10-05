#!/usr/bin/env python3
"""Apply known CIX rules only after observing the actual Actions identities."""
import json
from github_configure import api, payload, PREP, ROOT, REPO, results

checks = api('GET', REPO + '/commits/main/check-runs')
observed = {x['name']: x['app']['id'] for x in checks['check_runs']}
required = {'Repository checks', 'Gitflow policy', 'Dependency review'}
if not required.issubset(observed) or any(observed[x] != 15368 for x in required):
    raise SystemExit('Check names/application identities not observed; refuse rules')
existing = api('GET', REPO + '/rulesets') or []
known = {x['name']: x['id'] for x in existing}
for path in sorted(PREP.glob('ruleset-*.json')):
    data = json.loads(path.read_text())
    suffix = '/' + str(known[data['name']]) if data['name'] in known else ''
    api('PUT' if suffix else 'POST', REPO + '/rulesets' + suffix, data)
api('PATCH', REPO + '/code-scanning/default-setup', payload('code-scanning.json'))
ROOT.joinpath('data/github-rules-actions.json').write_text(json.dumps({
    'observed_checks': observed, 'actions': results}, indent=2) + '\n')
