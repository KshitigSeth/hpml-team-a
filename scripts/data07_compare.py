#!/usr/bin/env python3
"""One baseline run and one optimized run of DATA-07, with two figures.

Baseline: read every snapshot of the sample matches from the published
capture stream. Optimized: read the same snapshots from zstd-chunked tensor
shards. The shards are built here if missing, and every snapshot rebuilt
from them is compared with the capture before anything is timed.

Each timed read runs three times in a fresh Python process and the median is
reported. Reads happen with a warm page cache, so the timings compare decode
cost, not disk speed.

  python3 scripts/restore_data05.py --release evidence/data-05/native-v1/release --out runtime/data07/restored
  python3 scripts/data07_compare.py --restored runtime/data07/restored \
      --derived runtime/data07/derived --out evidence/data-07/compare-v1
"""
import argparse
import json
import sys
from pathlib import Path

import data07_benchmark as bench
import data07_store as store

INK, MUTED, GRID, PAPER = '#14272E', '#51676A', '#CCD8D3', '#F4F2EC'
BASELINE, OPTIMIZED = '#8FA9A8', '#0F7566'
LABELS = ['Baseline\ncapture stream', 'Optimized\nzstd chunks']


def measure(args):
    base = {'restored': str(args.restored.resolve()), 'derived': str(args.derived.resolve())}
    log = lambda text: print(text, file=sys.stderr, flush=True)
    sizes = {'native': 0, 'czst': 0}
    verified = 0
    for match in args.match:
        source = store.layout_path(args.derived, match, 'native', args.restored)
        target = store.layout_path(args.derived, match, 'czst')
        if not source.exists():
            raise SystemExit(f'Missing restored capture for {match}: run scripts/restore_data05.py first')
        if not (target / 'meta.json').exists():
            log(f'build zstd chunks for {match}')
            bench.child(dict(base, task='convert', match=match, layout='czst'))
        log(f'check {match} rebuilds exactly')
        verified += bench.child(dict(base, task='verify', match=match, layout='czst'))['snapshots_identical']
        sizes['native'] += store.tree_bytes(source)
        sizes['czst'] += store.tree_bytes(target)
    runs = {}
    for layout in ('native', 'czst'):
        log(f'time sequential read of {layout}, {bench.REPEATS} runs')
        runs[layout] = bench.repeated(dict(base, task='sequential', layout=layout, matches=args.match),
                                      ['seconds', 'snapshots_per_second', 'unit_rows_per_second'])
    if runs['native']['snapshots'] != runs['czst']['snapshots'] or runs['native']['snapshots'] != verified:
        raise ValueError('Baseline and optimized runs did not read the same snapshots')
    return {'version': 'data07-compare-v1', 'environment': bench.environment(), 'matches': args.match,
            'snapshots': verified, 'snapshots_identical_to_capture': verified,
            'baseline': dict(runs['native'], name='capture stream', bytes=sizes['native']),
            'optimized': dict(runs['czst'], name='zstd chunks', bytes=sizes['czst']),
            'speedup': runs['czst']['snapshots_per_second'] / runs['native']['snapshots_per_second'],
            'size_ratio': sizes['native'] / sizes['czst']}


def pair(values, unit, title, note, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family': 'Arial', 'font.size': 15, 'text.color': INK, 'axes.edgecolor': GRID,
                         'xtick.color': MUTED, 'ytick.color': INK, 'axes.labelcolor': MUTED})
    figure, axis = plt.subplots(figsize=(8, 3.6), facecolor=PAPER)
    axis.set_facecolor(PAPER)
    axis.barh([0, 1], values, height=0.55, color=[BASELINE, OPTIMIZED])
    axis.set_yticks([0, 1], LABELS)
    axis.invert_yaxis()
    for position, value in enumerate(values):
        axis.text(value, position, f'  {value:,.0f} {unit}', va='center', ha='left', fontweight='bold',
                  color=OPTIMIZED if position else INK)
    axis.set_xlim(0, max(values) * 1.42)
    axis.set_xlabel(note)
    axis.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda value, _: f'{value:,.0f}'))
    axis.grid(axis='x', color=GRID, linewidth=0.8)
    axis.set_axisbelow(True)
    axis.tick_params(length=0)
    for side in ('top', 'right', 'left'):
        axis.spines[side].set_visible(False)
    axis.set_title(title, loc='left', fontsize=18, fontweight='bold', pad=14)
    figure.savefig(path, dpi=200, bbox_inches='tight', facecolor=PAPER)
    plt.close(figure)


def draw(results, out):
    base, best = results['baseline'], results['optimized']
    count = len(results['matches'])
    pair([base['snapshots_per_second'], best['snapshots_per_second']], 'snapshots / s',
         f'Reading is {results["speedup"]:.0f}× faster', f'Snapshots read per second, {count} matches, median of {base["repeats"]} runs',
         out / 'read_speed.png')
    pair([base['bytes'] / 1e6, best['bytes'] / 1e6], 'MB',
         f'Storage is {results["size_ratio"]:.1f}× smaller', f'Size on disk for the same {count} matches (MB)', out / 'size.png')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--restored', type=Path, required=True)
    parser.add_argument('--derived', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--match', nargs='+', default=bench.SAMPLE)
    parser.add_argument('--plots-only', action='store_true', help='redraw figures from an existing results.json')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    saved = args.out / 'results.json'
    if not args.plots_only:
        saved.write_text(json.dumps(measure(args), indent=2, sort_keys=True) + '\n')
    results = json.loads(saved.read_text())
    draw(results, args.out)
    base, best = results['baseline'], results['optimized']
    print(f'{results["snapshots"]:,} snapshots, all identical to the capture')
    print(f'baseline  {base["snapshots_per_second"]:>10,.0f} snapshots/s  {base["bytes"] / 1e6:>7.1f} MB')
    print(f'optimized {best["snapshots_per_second"]:>10,.0f} snapshots/s  {best["bytes"] / 1e6:>7.1f} MB')
    print(f'{results["speedup"]:.0f}x faster, {results["size_ratio"]:.1f}x smaller')


if __name__ == '__main__':
    main()
