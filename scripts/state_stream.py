"""Read legacy snapshots or lossless compact deltas, including gzip streams."""
import argparse
import gzip
import json
from pathlib import Path

FIELDS = ['buildProgress', 'capture', 'defID', 'health', 'id', 'los', 'maxHealth',
          'paralyze', 'position', 'queue', 'teamID']


def open_text(path, mode='rt'):
    return gzip.open(path, mode, encoding='utf-8') if str(path).endswith('.gz') else open(path, mode, encoding='utf-8')


def iter_states(path):
    with open_text(path) as stream:
        first = json.loads(next(stream))
        if first.get('format') != 'bar-state-delta-v1':
            yield first
            for line in stream:
                yield json.loads(line)
            return
        if first['unit_fields'] != FIELDS or first['observation_hz'] != 30:
            raise ValueError('Unsupported compact observation schema')
        caches, orders, previous = {}, {}, None
        for line in stream:
            frame, keyframe, views = json.loads(line)
            if (previous is None and not keyframe) or (previous is not None and frame != previous + 1):
                raise ValueError('Missing keyframe or nonconsecutive compact frames')
            previous = frame
            if keyframe:
                caches, orders = {}, {}
            seen_teams = set()
            for team, ally, resources, order, changed, removed in views:
                if team in seen_teams:
                    raise ValueError('Duplicate perspective')
                seen_teams.add(team)
                cache = caches.setdefault(team, {})
                changed_ids = set()
                for record in changed:
                    mask, *values = record
                    if len(values) != len(FIELDS) or not isinstance(mask, int) or not 0 <= mask < 2 ** len(FIELDS):
                        raise ValueError('Invalid unit presence mask')
                    unit = {name: value for i, (name, value) in enumerate(zip(FIELDS, values)) if mask & (1 << i)}
                    identity = unit['id']
                    if identity in changed_ids:
                        raise ValueError('Duplicate changed unit')
                    changed_ids.add(identity)
                    cache[identity] = unit
                if len(set(removed)) != len(removed) or changed_ids.intersection(removed):
                    raise ValueError('Invalid removal set')
                for identity in removed:
                    del cache[identity]
                if order is not None:
                    orders[team] = order
                ids = orders[team]
                if len(ids) != len(set(ids)) or set(ids) != set(cache):
                    raise ValueError('Unit order/cache mismatch')
                yield {'kind': 'state', 'phase': 'GameFrame', 'frame': frame, 'timeSeconds': frame / 30,
                       'viewTeam': team, 'state': {'teamID': team, 'allyTeamID': ally, 'resources': resources,
                       'units': [cache[identity] for identity in ids] if ids else {}, 'visibility': first['visibility']}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    with open_text(args.destination, 'xt') as output:
        for row in iter_states(args.source):
            output.write(json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n')


if __name__ == '__main__':
    main()
