#!/usr/bin/env python3
"""Reconcile a DATA-02 coverage report with catalog and source fingerprints."""
import argparse
import hashlib
import json
from pathlib import Path


def summarize(coverage, inventory):
    result = {}
    for name, scope in coverage['scopes'].items():
        fields = {}
        omitted = scope['diagnostics'].get('non_own_queue_intentionally_omitted', 0)
        for path, counts in scope['fields'].items():
            counts = dict(counts)
            # A missing queue ancestor propagates once into each descendant path.
            # Attribute only the omissions established by unit ownership diagnostics.
            na = min(counts.get('missing', 0), omitted) if '.queue' in path else 0
            unexplained = counts.get('missing', 0) - na
            fields[path] = {'present': counts.get('present', 0), 'empty': counts.get('empty', 0),
                            'null': counts.get('null', 0), 'not_applicable_non_own_queue': na,
                            'unexpected_missing': unexplained, 'invalid_container': counts.get('invalid_container', 0),
                            'hidden': None, 'unavailable': None}
        result[name] = {'state_rows': scope['state_rows'], 'fields': fields,
                        'unexpected_missing_total': sum(v['unexpected_missing'] for v in fields.values()),
                        'null_total': sum(v['null'] for v in fields.values())}
    return {'inventory_version': inventory['inventory_version'], 'source_sha256': coverage['source_sha256'],
            'classification_limits':'Null hidden/unavailable counts mean not identifiable from this export, not zero. Candidate fields absent from schema are listed separately, not counted as per-row extraction failures. Descendant field totals use mixed unit/entry opportunities; never sum them into a completeness percentage.',
            'scopes': result,
            'unsupported_candidates': [f['path'] for f in inventory['fields'] if f['status']=='not_captured']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--coverage',type=Path,default=Path('evidence/data-02/field_coverage.json'))
    parser.add_argument('--inventory',type=Path,default=Path('schemas/observation_field_inventory.json'))
    parser.add_argument('--out',type=Path,default=Path('evidence/data-02/availability_summary.json'))
    args=parser.parse_args()
    coverage=json.loads(args.coverage.read_text());inventory=json.loads(args.inventory.read_text())
    if coverage['inventory_version'] != inventory['inventory_version']:
        raise ValueError('Coverage and inventory versions differ; rerun profiling')
    for filename, expected in inventory['source_sha256'].items():
        if hashlib.sha256(Path(filename).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Exporter source changed since inventory audit: {filename}')
    result=summarize(coverage, inventory)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2)+'\n')
    print('Wrote',args.out)

if __name__=='__main__': main()
