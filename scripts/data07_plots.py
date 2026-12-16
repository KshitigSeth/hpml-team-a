#!/usr/bin/env python3
"""Draw the DATA-07 figures from results.json.

  python3 scripts/data07_plots.py evidence/data-07/sample-v1
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

INK, MUTED, GRID = '#191919', '#666666', '#e6e6e6'
SERIES = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac']
NAMES = {'native': 'native delta stream (published)', 'jsonl': 'JSONL + line index', 'jsonl-zst': 'JSONL, one zstd stream',
         'parquet': 'Parquet (zstd)', 'npy': 'tensor shards (raw .npy)', 'czst': 'tensor shards (zstd chunks)',
         'czst-shuf': 'tensor shards (zstd chunks, byte shuffle)'}
plt.rcParams.update({'font.size': 10, 'axes.edgecolor': GRID, 'axes.labelcolor': MUTED, 'xtick.color': MUTED,
                     'ytick.color': MUTED, 'text.color': INK, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': 0.8, 'axes.axisbelow': True,
                     'figure.dpi': 160, 'savefig.bbox': 'tight', 'legend.frameon': False})


def number(value):
    return f'{value:,.0f}' if value >= 100 else f'{value:,.1f}' if value >= 10 else f'{value:,.2f}'


def bars(axis, labels, values, unit, color=SERIES[0]):
    positions = range(len(labels))
    axis.barh(positions, values, height=0.6, color=color)
    axis.set_yticks(positions, labels)
    axis.invert_yaxis()
    axis.grid(axis='y', visible=False)
    for position, value in zip(positions, values):
        axis.text(value, position, f'  {number(value)} {unit}', va='center', ha='left', color=INK)
    axis.set_xlim(0, max(values) * 1.28)
    axis.tick_params(length=0)


def figure_size(results, out):
    layouts = ['jsonl', 'npy', 'native', 'parquet', 'jsonl-zst', 'czst-shuf', 'czst']
    total = {layout: sum(r['bytes'] for r in results['conversion'] if r['layout'] == layout) for layout in layouts if layout != 'native'}
    total['native'] = sum(m['native_bytes'] for m in results['sample'])
    figure, axis = plt.subplots(figsize=(7.2, 3.4))
    bars(axis, [NAMES[l] for l in layouts], [total[l] / 2 ** 20 for l in layouts], 'MiB')
    axis.set_xlabel('Size on disk for the five sample matches (MiB)')
    axis.set_title('Storage size by layout, same records', loc='left', fontsize=12)
    figure.savefig(out / 'size.png')
    plt.close(figure)


def figure_sequential(results, out):
    rows = sorted(results['sequential'], key=lambda r: -r['snapshots_per_second'])
    figure, axis = plt.subplots(figsize=(7.2, 3.4))
    bars(axis, [NAMES[r['layout']] for r in rows], [r['snapshots_per_second'] / 1000 for r in rows], 'k/s')
    axis.set_xlabel('Snapshots decoded to arrays per second, thousands (warm cache, one process)')
    axis.set_title('Sequential read speed by layout', loc='left', fontsize=12)
    figure.savefig(out / 'sequential.png')
    plt.close(figure)


def figure_random(results, out):
    lines = [('jsonl', 'per_frame', 'JSONL + line index'), ('parquet', 'per_frame', 'Parquet'),
             ('npy', 'per_frame', 'raw .npy, frame by frame'), ('czst', 'slice', 'zstd chunks, slice read'),
             ('npy', 'slice', 'raw .npy, slice read')]
    figure, axis = plt.subplots(figsize=(7.6, 4.2))
    for color, (layout, path, label) in zip(SERIES, lines):
        rows = sorted((r for r in results['random_windows'] if r['layout'] == layout and r['read_path'] == path),
                      key=lambda r: r['history'])
        x, y = [r['history'] for r in rows], [r['observations_per_second'] for r in rows]
        axis.plot(x, y, color=color, linewidth=2, marker='o', markersize=6, markeredgecolor='white', markeredgewidth=1.5, label=label)
    axis.set_xscale('log', base=2)
    axis.set_yscale('log')
    axis.set_xticks([1, 8, 32, 128], ['1', '8', '32', '128'])
    axis.set_xlim(0.8, 160)
    axis.minorticks_off()
    axis.set_xlabel('History length H (observations per window)')
    axis.set_ylabel('Observations per second (log scale)')
    axis.set_title('Random-window read speed, identical batches from every layout', loc='left', fontsize=12)
    handles, names = axis.get_legend_handles_labels()
    axis.legend(handles[::-1], names[::-1], loc='center left', bbox_to_anchor=(1.01, 0.5), fontsize=9)
    figure.savefig(out / 'random_windows.png')
    plt.close(figure)


def figure_loader(results, out):
    figure, axis = plt.subplots(figsize=(6.8, 3.8))
    series = (('workers_long_hash_only', 'batches built in workers, not sent back'),
              ('workers_long', 'batches sent back to the training process'))
    for color, (kind, label) in zip(SERIES, series):
        rows = sorted((r for r in results['loader'] if r['varied'] == kind and r['workers'] > 0), key=lambda r: r['workers'])
        x, y = [r['workers'] for r in rows], [r['windows_per_second'] for r in rows]
        axis.plot(x, y, color=color, linewidth=2, marker='o', markersize=6, markeredgecolor='white', markeredgewidth=1.5, label=label)
    single = next(r for r in results['loader'] if r['varied'] == 'workers_long' and r['workers'] == 0)['windows_per_second']
    axis.axhline(single, color=MUTED, linewidth=1, linestyle=(0, (4, 3)))
    axis.text(8, single, f'no workers, in process: {single:,.0f}  ', va='bottom', ha='right', color=MUTED, fontsize=9)
    axis.set_xticks([1, 2, 4, 8])
    axis.set_xlim(0.6, 8.4)
    axis.set_ylim(bottom=0)
    axis.set_xlabel('Loader worker processes')
    axis.set_ylabel('Windows per second (H=32, batch 64)')
    axis.set_title('Loader-only throughput, raw .npy shards', loc='left', fontsize=12)
    axis.legend(loc='upper left', fontsize=8)
    figure.savefig(out / 'loader_workers.png')
    plt.close(figure)


def figure_sampling(results, out):
    labels = {'uniform': 'every window\nequally likely', 'match_balanced': 'match\nbalanced',
              'match_phase_balanced': 'match and phase\nbalanced'}
    rows = [r for r in results['schedule']['rows'] if r['history'] == 32 and r['strategy'] in labels]
    figure, axis = plt.subplots(figsize=(6.0, 3.6))
    values = [r['top_match_share'] * 100 for r in rows]
    axis.bar(range(len(rows)), values, width=0.55, color=SERIES[0])
    even = 100 / results['schedule']['training_matches']
    axis.axhline(even, color=MUTED, linewidth=1, linestyle=(0, (4, 3)))
    axis.text(0.5, even, f'even share {even:.1f}%', va='top', ha='center', color=MUTED, fontsize=9)
    for position, value in enumerate(values):
        axis.text(position, value, f'{value:.1f}%', ha='center', va='bottom', color=INK)
    axis.set_xticks(range(len(rows)), [labels[r['strategy']] for r in rows])
    axis.grid(axis='x', visible=False)
    axis.set_ylim(0, max(values) * 1.2)
    axis.set_ylabel('Largest match share of draws (%)')
    axis.set_title('Largest match share, 14 training matches, H=32', loc='left', fontsize=12)
    figure.savefig(out / 'sampling_balance.png')
    plt.close(figure)


def main():
    root = Path(sys.argv[1])
    results = json.loads((root / 'results.json').read_text())
    out = root / 'plots'
    out.mkdir(exist_ok=True)
    for draw in (figure_size, figure_sequential, figure_random, figure_loader, figure_sampling):
        draw(results, out)
    print(f'wrote {out}')


if __name__ == '__main__':
    main()
