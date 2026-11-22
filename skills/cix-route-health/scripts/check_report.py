#!/usr/bin/env python3
"""Check a supplied JSON report for basic structural and consistency errors."""
import json
import sys
from datetime import datetime

STAGES = ('resolved', 'admitted', 'consumed', 'executed', 'replied', 'acknowledged')
STATUSES = {'passed', 'failed', 'unknown', 'not_applicable'}

def timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError('timestamp must include UTC timezone')

def validate(report):
    for key in ('schema_version', 'observed_at', 'scope', 'coverage', 'environment', 'routes', 'next_action'):
        if key not in report:
            raise ValueError('missing ' + key)
    if report['schema_version'] != 1:
        raise ValueError('unsupported schema version')
    timestamp(report['observed_at'])
    c = report['coverage']
    if not (isinstance(c['requested'], int) and isinstance(c['inspected'], int)
            and 0 <= c['inspected'] <= c['requested'] and isinstance(c['uninspected'], list)):
        raise ValueError('invalid coverage')
    for key in ('caller_host', 'tools', 'ui'):
        if key not in report['environment']:
            raise ValueError('missing environment ' + key)
    for route in report['routes']:
        for key in ('target_id', 'target_host', 'caller_host', 'path', 'observed_at', 'stages', 'blocker', 'next_action'):
            if key not in route:
                raise ValueError('missing route ' + key)
        timestamp(route['observed_at'])
        for name in STAGES:
            stage = route['stages'][name]
            if stage['status'] not in STATUSES:
                raise ValueError('invalid stage status')
            timestamp(stage['observed_at'])
            if stage['status'] in {'passed', 'failed'} and not stage['evidence']:
                raise ValueError(name + ' claim needs evidence')
        # Same-path downstream success cannot follow an explicit failed predecessor.
        failed = False
        for name in STAGES:
            status = route['stages'][name]['status']
            if failed and status == 'passed':
                raise ValueError('downstream success after failure: separate operation records')
            failed |= status == 'failed'
    return report

if __name__ == '__main__':
    try:
        with open(sys.argv[1], encoding='utf-8') as source:
            validate(json.load(source))
        print('valid route report')
    except (ValueError, KeyError, TypeError, IndexError, OSError) as error:
        print('invalid route report: ' + str(error), file=sys.stderr)
        sys.exit(1)
