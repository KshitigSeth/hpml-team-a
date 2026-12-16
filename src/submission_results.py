"""Render the DATA-06 scaling table and figure from the recorded batch reports."""

import argparse
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def scaling_rows():
    config = json.loads((ROOT / 'configs/data06-gcp-scaling.json').read_text())
    with (ROOT / config['jobs']).open(newline='') as stream:
        jobs = list(csv.DictReader(stream))
    reports = json.loads((ROOT / config['report']).read_text())['reports']
    baseline = reports[str(config['baseline_workers'])]
    baseline_rate = 3600 * baseline['fresh_validated'] / baseline['elapsed_seconds']
    rows = []
    for workers in config['workers']:
        run = reports[str(workers)]
        if run['workers'] != workers or [match['job'] for match in run['matches']] != jobs:
            raise ValueError(f'Unexpected workload for {workers} workers')
        if any(run['resource_profile_start'][key] != value
               for key, value in config['cgroup_limits'].items()):
            raise ValueError(f'Unexpected resource limits for {workers} workers')
        rate = 3600 * run['fresh_validated'] / run['elapsed_seconds']
        speedup = rate / baseline_rate
        rows.append((workers, rate, run['validated_player_hours_per_day'],
                     run['batch_cpu_hours_per_validated_game'],
                     int(run['resource_profile_end']['memory.peak']) / 2**30,
                     run['mean_capture_bytes_per_validated_game'] / 2**20,
                     speedup, speedup / workers, run['failed_matches']))
    return rows


def write_figure(rows, output):
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    labels = [str(row[0]) for row in rows]
    figure, axes = plt.subplots(1, 2, figsize=(8, 3.15), layout='constrained')
    for ax, column, title in zip(axes, (1, 4), ('Validated games/hour', 'Peak memory (GiB)')):
        values = [row[column] for row in rows]
        bars = ax.bar(labels, values, color=['#566678', '#187995', '#187995'], width=0.58)
        ax.bar_label(bars, fmt='%.2f', padding=4)
        ax.set_ylim(0, max(values) * 1.21)
        ax.set(title=title, xlabel='Replay workers')
        ax.set_axisbelow(True)
        ax.grid(axis='y', alpha=0.2)
        ax.spines[['top', 'right']].set_visible(False)
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output, dpi=180)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--figure', type=Path, help='Also write a PNG of throughput and peak memory.')
    args = parser.parse_args()
    rows = scaling_rows()
    print('| Workers | Validated games/hour | Validated player-hours/day | CPU-hours/game | '
          'Peak memory (GiB) | Mean capture (MiB/game) | Speedup | Efficiency | Failed matches |')
    print('| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |')
    for count, rate, player_hours, cpu_hours, memory, size, speedup, efficiency, failed in rows:
        print(f'| {count} | {rate:.2f} | {player_hours:.2f} | {cpu_hours:.3f} | '
              f'{memory:.2f} | {size:.2f} | {speedup:.2f}× | {efficiency:.1%} | {failed} |')
    if args.figure:
        write_figure(rows, args.figure)


if __name__ == '__main__':
    main()
