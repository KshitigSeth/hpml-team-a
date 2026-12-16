"""Check draft causal joins and wait eligibility against golden examples."""
import json
from pathlib import Path


def run(case):
    stride = 30 // case['hz']
    snapshots = []
    results = []
    # Chunks are consecutive portions of one match/view. Keep snapshots across them.
    for chunk in case['chunks']:
        snapshots.extend(chunk['snapshots'])
        for action in chunk['actions']:
            frame = action['frame']
            prior = [s for s in snapshots if s < frame]
            selected = max(prior) if prior else None
            results.append({
                'id': action['id'],
                'observation': selected,
                'age': frame - selected if selected is not None else None,
                'order_key': [frame, action['packet'], action['index']],
            })
    if [r['order_key'] for r in results] != sorted(r['order_key'] for r in results):
        raise ValueError('Actions are out of packet order')
    waits = []
    for interval in case['intervals']:
        eligible = (interval['complete'] and interval['coverage'] == 'audited'
                    and interval['known_player'] and not interval['unknown_messages'])
        waits.append('wait' if eligible and not interval['actions'] else
                     'actions' if eligible else 'ineligible')
    return {'joins': results, 'intervals': waits, 'stride': stride}


if __name__ == '__main__':
    cases = json.loads(Path(__file__).with_name('golden.json').read_text())
    for case in cases:
        actual = run(case)
        if actual != case['expected']:
            raise SystemExit(f"Failed {case['name']}: {actual}")
        print(case['name'], 'passed')
