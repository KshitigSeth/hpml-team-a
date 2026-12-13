#!/usr/bin/env python3
"""Exercise Team B's actual feature normalizer with a DATA-03 candidate record."""

import argparse
import json
from pathlib import Path
import sys

from player_observation import RADAR_MASKED_CANDIDATE
from restricted_view_adapter import RestrictedViewAdapter
from run_data01 import sha256
from validate_visibility_probe import validate


def audit(probe, team_b_root):
    sys.path.insert(0, str(team_b_root))
    from bar_policy.features import FeatureSpec

    validated = validate(probe, 'active_player')
    adapter = RestrictedViewAdapter('contract-fixture', 0, 0, [0, 2], perspective_mode='active_player',
                                    schema_version=RADAR_MASKED_CANDIDATE)
    examples = {}
    with probe.open() as stream:
        for line in stream:
            row = json.loads(line)
            if row['kind'] != 'player_probe':
                continue
            current = adapter.step(row)
            if current['frame'] in (120, 240, 360):
                examples[current['frame']] = current
    if examples.keys() != {120, 240, 360}:
        raise ValueError('Missing controlled checkpoints')

    legacy = json.loads((team_b_root / 'fixtures/b01/v0/early_game.input.json').read_text())
    fitted = FeatureSpec.fit([legacy])
    positive = fitted.encode(legacy)
    if positive.n_units_total < 1 or not positive.resource_observed.any():
        raise ValueError('The legacy positive control failed')
    results = []
    for frame, observation in examples.items():
        result = fitted.encode(observation)
        results.append({
            'source_frame': frame, 'source_contacts': len(observation['contacts']),
            'source_memory_records': len(observation['memory']),
            'source_resource_status': observation['resources']['status'],
            'encoded_frame': result.frame, 'encoded_units': result.n_units_total,
            'encoded_observed_resource_features': int(result.resource_observed.sum()),
        })
    return {
        'feature_normalizer_sha256': sha256(team_b_root / 'bar_policy/features.py'),
        'input_probe_sha256': validated['source_sha256'], 'observation_schema': RADAR_MASKED_CANDIDATE,
        'legacy_control': {'encoded_units': positive.n_units_total,
                           'encoded_observed_resource_features': int(positive.resource_observed.sum())},
        'candidate_checkpoints': results,
        'preserves_observations_for_tested_input': all(
            r['encoded_frame'] == r['source_frame'] and r['encoded_units'] > 0
            and r['encoded_observed_resource_features'] > 0 for r in results
        ),
        'history_validation': 'Pending a consumer that preserves the DATA-03 observation records through feature encoding.',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('probe', type=Path)
    parser.add_argument('--team-b-root', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.probe, args.team_b_root.resolve()), indent=2))


if __name__ == '__main__':
    main()
