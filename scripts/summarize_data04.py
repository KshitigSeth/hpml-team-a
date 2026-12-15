"""Summarize DATA-04 joins, packet conservation and candidate reference checks."""
import argparse
from collections import Counter
import json
from pathlib import Path
from audit_data04 import rows


def summarize(root):
    summary = json.loads((root / 'decoded/summary.json').read_text())
    commands = list(rows(root / 'decoded/commands.jsonl'))
    packets = list(rows(root / 'decoded/command_packets.jsonl'))
    expected = []
    for packet in packets:
        units = packet['unit_ids']
        for index, command in enumerate(packet['commands']):
            if packet['pairwise'] and index >= len(units):
                break
            recipients = units[index:index+1] if packet['pairwise'] else units
            expected.append((packet['packet_index'], index, packet['frame'],
                             packet['player_id'], recipients, command['command_id'],
                             command['params'], command['options']))
    actual = [(c['packet_index'], c['command_index'], c['frame'], c['player_id'],
               c['unit_ids'], c['command_id'], c['params'], c['options']) for c in commands]
    if expected != actual:
        raise ValueError('Expanded commands differ from ordered packet contents')
    joins = json.loads((root / 'join-audit.json').read_text())
    lifetimes = json.loads((root / 'full-lifetime-audit.json').read_text())
    callbacks = json.loads((root / 'callback-audit.json').read_text())
    refs = Counter()
    for order in lifetimes['orders']:
        refs['orders_with_candidate_unit_target'] += int(order['target_reviewed'])
        for ref in order['references']:
            refs[ref['role'] + '_occurrences'] += 1
            refs[ref['role'] + ('_present' if ref['present_at_predecessor'] else '_absent')] += 1
    per_family = {}
    for packet in packets:
        family = per_family.setdefault(packet['network_type'], Counter())
        family['packets'] += 1
        family['commands_in_packets'] += len(packet['commands'])
        family['pairwise_packets'] += int(packet['pairwise'])
    return dict(replay_sha256=summary['sha256'], ordered_expansion_matches=True,
                packet_families=per_family, packet_type_counts_all_frames=summary['packet_type_counts'],
                decoded_packets=len(packets), decoded_records=len(commands),
                first_gameover_frame=summary['gameover_messages'][0]['frame'],
                join_counts=joins['counts'], age_frames=joins['age_frames'],
                reference_counts=refs, callback_comparison=callbacks,
                limits=['Packet family counts use the full stream.',
                        'Candidate targets use the B02 single-parameter unit-target heuristic and ID range below 32000.',
                        'Presence in the exported view does not establish a live entity.',
                        'Lua and other unparsed gameplay messages prevent general wait labels.',
                        'Callback candidates do not establish execution.'])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root', type=Path)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    args.out.write_text(json.dumps(summarize(args.root), indent=2) + '\n')
