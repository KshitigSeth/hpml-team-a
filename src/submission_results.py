"""Build the static submission dashboard from committed measurements.

This collector never runs an experiment or modifies its source evidence. Rows
are recorded individual runs, published aggregates, or validation outcomes
with an explicit source selector. The same physical recordings can appear in
two published comparisons (e.g. reused legacy runs); they are labeled reused.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "results/dashboard"
FIGURES = ROOT / "results/figures"


def read(path):
    return json.loads((ROOT / path).read_text())


def numeric(values, omit=()):
    return {k: v for k, v in values.items()
            if k not in omit and isinstance(v, (int, float, bool))}


def collect():
    records = []

    def add(study, run, tag, path, selector, metrics, settings=None, scope="recorded"):
        assert (ROOT / path).is_file(), path
        records.append(dict(study=study, run=run, tag=tag, scope=scope,
                            source=path, selector=selector, settings=settings or {},
                            metrics=metrics))

    for capture in ("baseline", "full-a", "full-b"):
        path = f"evidence/data-01/{capture}/metrics.json"
        if not (ROOT / path).is_file():
            continue
        manifest = f"evidence/data-01/{capture}/manifest.json"
        for stage, values in read(path).items():
            add("DATA-01 baseline", f"{capture}: {stage}", "baseline", path, stage,
                numeric(values), {"manifest": manifest, "stage": stage})

    for study, path, labels in (
        ("Capture JSON v2", "evidence/capture-benchmark/v2/runs.json",
         {"legacy": "baseline", "compact": "optimized", "control": "control"}),
        ("Capture JSON v3", "evidence/capture-benchmark/v3/runs.json",
         {"legacy": "baseline", "compact": "optimized", "control": "control"}),
        ("Native opening v1", "evidence/capture-native/v1/opening/runs.json",
         {"compact": "baseline"}),
        ("Native opening", "evidence/capture-native/v2/opening/runs.json",
         {"compact": "baseline", "native": "ablation", "native-field": "optimized"}),
        ("Native field deltas", "evidence/capture-native/v2/suite/runs.json",
         {"compact": "baseline", "native": "ablation", "native-field": "optimized"}),
    ):
        for i, values in enumerate(read(path)):
            metrics = numeric(values["measurement"])
            metrics.update({f"capture_{key}": val for key, val in numeric(values["profile"]).items()})
            settings = {"mode": values["mode"], "frames": values["profile"].get("frames")}
            if "reused_from" in values:
                settings["reused_from"] = values["reused_from"]
            add(study, values["name"], labels[values["mode"]], path, str(i), metrics,
                settings, "reused" if "reused_from" in values else "recorded")

    # Historical failures are tracked as their own records with no successful
    # performance metric assigned to incomplete work.
    for study, label, path, key in (
        ("Capture JSON v1", "Interrupted legacy capture", "evidence/capture-benchmark/v1/failure.json", "cause"),
        ("Native opening v1", "Interrupted native initialization", "evidence/capture-native/v1/interrupted.json", "reason"),
        ("DATA-03 controlled suite", "First controlled attempt", "evidence/data-03/controlled_first_attempt.json", "cause"),
    ):
        data = read(path)
        add(study, label, "failed", path, "root", numeric(data),
            {"reason": data[key]}, "failed")
    path = "evidence/data-02/field_coverage.json"
    data = read(path)
    add("DATA-02 inventory", "Full capture scan", "audit", path, "scopes.all_perspectives",
        {"state_rows": data["scopes"]["all_perspectives"]["state_rows"],
         "wall_seconds": data["profiling_wall_seconds"], "uncompressed_bytes": data["uncompressed_bytes"]})
    path = "evidence/data-03/adapter-performance-v1/measurements.json"
    data = read(path)
    for workload, variants in data["workloads"].items():
        for mode in ("baseline", "candidate"):
            v = variants[mode]
            for i, trial in enumerate(v["trials"]):
                add("DATA-03 adapter", f"{workload} {mode} #{i+1}",
                    "baseline" if mode == "baseline" else "optimized", path,
                    f"workloads.{workload}.{mode}.trials.{i}", numeric(trial),
                    {"workload": workload, "mode": v["mode"], "host": v["host"],
                     "python": v["python"], "CPU": data["configuration"]["cpu"]})

    path = "evidence/data-04/full-a-summary.json"
    data = read(path)
    for rate, values in data["join_counts"].items():
        ages = data["age_frames"][rate]
        add("DATA-04 timing", f"{rate} Hz observation grid", "baseline" if rate == "30" else "candidate",
            path, f"join_counts.{rate}",
            {**numeric(values), "minimum_age_frames": min(map(int, ages)),
             "maximum_age_frames": max(map(int, ages))}, {"capture_hz": 30, "input_hz": int(rate)}, "audit")

    for directory, study, tag in (
        ("evidence/data-05/completion/matches", "DATA-05 historical captures", "historical"),
        ("evidence/data-05/native-v1/matches", "DATA-05 native release", "optimized"),
    ):
        for p in sorted((ROOT / directory).glob("*.run.json")):
            path = p.relative_to(ROOT).as_posix()
            data = read(path)
            metrics = {}
            for stage, values in data["metrics"].items():
                metrics.update({f"{stage}_{key}": val for key, val in numeric(values).items()})
            metrics.update({key: val for key, val in numeric(data["status"]).items()
                            if key in ("started_unix", "finished_unix", "complete")})
            add(study, p.name.split(".")[0], tag, path, "metrics", metrics,
                {"split": data["status"]["split"], "manifest": data.get("publication_manifest")})
    path = "evidence/data-05/unit-keyed-v1/acceptance-audit.json"
    add("DATA-05 acceptance", "Train-only refit and history audit", "audit", path, "root",
        numeric(read(path)), {"train": 14, "validation": 3, "test": 3}, "audit")

    path = "evidence/data-06/local-join-verification.json"
    data = read(path)
    for mode in ("indexed", "disk_index"):
        add("DATA-06 real join", mode, "baseline" if mode == "indexed" else "optimized",
            path, mode, numeric(data[mode]), {"platform": data["platform"], "python": data["python"]})
    for i, run in enumerate(data["synthetic_scaling"]["runs"]):
        for mode, memory in run["maximum_rss_bytes"].items():
            add("DATA-06 join memory", f"{run['state_rows']:,} rows: {mode}",
                "baseline" if mode == "indexed" else "optimized", path,
                f"synthetic_scaling.runs.{i}.maximum_rss_bytes.{mode}",
                {"maximum_rss_bytes": memory, "output_byte_equivalence": run["output_byte_equivalence"]},
                {"state_rows": run["state_rows"], "state_bytes": run["state_bytes"], "platform": data["platform"]})

    def add_batch(study, path, selector, batch, tag):
        metrics = numeric(batch)
        metrics["memory_peak_bytes"] = int(batch["resource_profile_end"]["memory.peak"])
        for group in ("measured_stage_wall_seconds_sum", "measured_playback_profile_seconds_sum"):
            for key, val in numeric(batch[group]).items():
                metrics[f"{group}.{key}"] = val
        limits = batch["resource_profile_start"]
        settings = {"workers": batch["workers"], "cpu_max": limits["cpu_max"],
                    "memory_max": limits["memory_max"], "swap_max": limits["swap_max"],
                    "cache_policy": batch["cache_policy"], "CPU": batch["storage"]["cpu_model"]}
        add(study, f"{batch['workers']} workers", tag, path, selector, metrics, settings)
        for i, match in enumerate(batch["matches"]):
            job = match["job"]
            add(study + " per replay", job["map_name"] + " / " + job["replay_id"][:8],
                tag, path, f"{selector}.matches.{i}", numeric(match),
                {"workers": batch["workers"], "replay_id": job["replay_id"],
                 "game_version": job["game_version"], "duration_s": job["duration_s"],
                 "state": match["state"]}, "recorded")

    path = "evidence/data-06/gcp-scaling.json"
    for workers, batch in read(path)["reports"].items():
        add_batch("DATA-06 GCP scaling", path, f"reports.{workers}", batch,
                  "baseline" if workers == "1" else "optimized")
    path = "evidence/data-06/gcp-restart.json"
    add("DATA-06 restart", "Interrupted and resumed batch", "audit", path, "verification",
        numeric(read(path)["verification"]), scope="audit")
    path = "evidence/data-06/offline-restart-proof.json"
    add("DATA-06 restart", "Offline interrupted join", "audit", path, "root",
        numeric(read(path)), scope="audit")
    path = "results/verification/join-memory-rerun.json"
    for i, trial in enumerate(read(path)["runs"]):
        for mode, values in trial["measurements"].items():
            add("DATA-06 submission reproduction", f"{trial['state_rows']:,} rows: {mode}",
                "reproduction", path, f"runs.{i}.measurements.{mode}", numeric(values),
                {"state_rows": trial["state_rows"], "original_measurement": False})
    path = "evidence/data-06/gcp-pilot.json"
    data = read(path)
    add("DATA-08 pilot", "Second game version", "pilot", path, "root",
        {"wall_seconds": data["wall_seconds"], "engine_units": data["unit_table"]["engine_units"],
         "pairs_verified": data["causal_audit"]["pairs_verified"]},
        {"capture_commit": data["capture_commit"]})

    path = "evidence/data-07/sample-v1/results.json"
    data = read(path)
    for category in ("conversion", "sequential", "random_windows", "loader"):
        for i, row in enumerate(data[category]):
            mode = row["layout"]
            settings = {k: row[k] for k in ("layout", "replay_id", "batch_size", "history",
                        "workers", "read_path", "varied", "repeats", "windows") if k in row}
            tag = "baseline" if mode == "native" else ("optimized" if mode == "czst" else "ablation")
            add("DATA-07 " + category, f"{mode} #{i+1}", tag, path, f"{category}.{i}",
                numeric(row), settings, "aggregate" if row.get("repeats", 1) > 1 else "recorded")
    for i, row in enumerate(data["schedule"]["rows"]):
        add("DATA-07 sampler", f"{row['strategy']} H={row['history']}",
            "baseline" if row["strategy"] == "uniform" else "optimized", path,
            f"schedule.rows.{i}", numeric(row), {"strategy": row["strategy"], "history": row["history"]})
    path = "evidence/data-07/compare-v1/results.json"
    data = read(path)
    for mode in ("baseline", "optimized"):
        add("DATA-07 short comparison", data[mode]["name"], mode, path, mode,
            numeric(data[mode]), {"repeats": data[mode]["repeats"], "warm_cache": True}, "aggregate")
    path = "results/verification/data07-rerun.json"
    data = read(path)
    for mode in ("baseline", "optimized"):
        add("DATA-07 submission reproduction", data[mode]["name"], "reproduction", path,
            mode, numeric(data[mode]), {"original_measurement": False, "repeats": data[mode]["repeats"]}, "aggregate")
    path = "evidence/data-07/sample-v1/join-trial.json"
    for i, row in enumerate(read(path)["matches"]):
        for mode in ("embedded", "chunked"):
            add("DATA-07 order reads", f"{row['replay_id'][:8]} {mode}",
                "baseline" if mode == "embedded" else "optimized", path, f"matches.{i}.{mode}",
                numeric(row[mode]), {"orders": row["orders"], "repeats": 3}, "aggregate")
    path = "results/verification/data07-order-read-rerun.json"
    for i, row in enumerate(read(path)["matches"]):
        for mode in ("embedded", "chunked"):
            add("DATA-07 order-read reproduction", f"{row['replay_id'][:8]} {mode}",
                "reproduction", path, f"matches.{i}.{mode}", numeric(row[mode]),
                {"original_measurement": False, "orders": row["orders"]}, "aggregate")
    path = "evidence/data-07/sample-v1/openzl-trial.json"
    for variant, row in read(path)["runs"].items():
        for mode, values in row["total"].items():
            add("DATA-07 OpenZL trial", f"{variant} / {mode}", "baseline" if mode == "czst" else "ablation",
                path, f"runs.{variant}.total.{mode}", numeric(values), {"repeats": row["repeats"]}, "aggregate")

    path = "evidence/data-08/raw-expansion-wave-001-v1/capture-report.json"
    add_batch("DATA-08 production wave", path, "root", read(path), "production")
    path = "evidence/data-08/raw-expansion-wave-001-v1/quality.json"
    add("DATA-08 final corpus", "Eight new captures", "audit", path, "root", numeric(read(path)), scope="audit")
    return records


def headline():
    compact_path = "evidence/capture-benchmark/v3/results.json"
    native_path = "evidence/capture-native/v2/suite/results.json"
    gcp_path = "evidence/data-06/gcp-scaling.json"
    join_path = "evidence/data-06/local-join-verification.json"
    loader_path = "evidence/data-07/compare-v1/results.json"
    adapter_path = "evidence/data-03/adapter-performance-v1/measurements.json"
    compact = read(compact_path)["median_profiles"]
    native = read(native_path)["median_profiles"]
    gcp = read(gcp_path)["reports"]
    memory = read(join_path)["synthetic_scaling"]["runs"][-1]["maximum_rss_bytes"]
    loader = read(loader_path)
    adapter = read(adapter_path)["workloads"]["replay"]
    return [
        ("JSON capture window", "seconds", compact["legacy"]["window_seconds"], compact["compact"]["window_seconds"], compact_path),
        ("Native capture window", "seconds", native["compact"]["window_seconds"], native["native-field"]["window_seconds"], native_path),
        ("Observation adapter replay fixture", "seconds", adapter["baseline"]["medians"]["wall_seconds"], adapter["candidate"]["medians"]["wall_seconds"], adapter_path),
        ("Million-row join peak RSS", "MiB", memory["indexed"]/2**20, memory["disk_index"]/2**20, join_path),
        ("Eight-replay batch", "minutes", gcp["1"]["elapsed_seconds"]/60, gcp["4"]["elapsed_seconds"]/60, gcp_path),
        ("Validated games per hour", "games/h", gcp["1"]["validated_games_per_hour"], gcp["4"]["validated_games_per_hour"], gcp_path),
        ("Sequential reads (short DATA-07 comparison)", "snapshots/s", loader["baseline"]["snapshots_per_second"], loader["optimized"]["snapshots_per_second"], loader_path),
        ("Storage (short DATA-07 comparison)", "MB", loader["baseline"]["bytes"]/1e6, loader["optimized"]["bytes"]/1e6, loader_path),
    ]


def write_dashboard(records):
    DASH.mkdir(parents=True, exist_ok=True)
    (DASH / "runs.json").write_text(json.dumps(records, indent=2) + "\n")
    with (DASH / "runs.csv").open("w", newline="") as stream:
        fields = list(records[0])
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in records:
            writer.writerow({**row, "settings": json.dumps(row["settings"], sort_keys=True),
                             "metrics": json.dumps(row["metrics"], sort_keys=True)})
    md = [
        "# Recorded experiment dashboard", "",
        "Historical export of committed measurements. Each row includes its experiment, label,",
        "whether it is a recorded run, reused record, published aggregate, or audit, and",
        "the original evidence path and selector. The collector does not create measurements.",
        "The benchmark environments and commands are indexed in [configs/](../../configs/README.md).",
        "", "- [Download or open the interactive HTML export](index.html)",
        "- [Run records, CSV](runs.csv) · [JSON](runs.json)",
        "", "## Matched before and after comparisons", "",
        "| Experiment | Metric unit | Baseline | Optimized | Evidence |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for title, unit, before, after, source in headline():
        md.append(f"| {title} | {unit} | {before:,.2f} | {after:,.2f} | [Recorded result](../../{source}) |")
    md.extend(["", "## Experiment index", "", "| Study | Exported records | Source files |",
               "| --- | ---: | --- |"])
    for study in dict.fromkeys(row["study"] for row in records):
        rows = [row for row in records if row["study"] == study]
        sources = list(dict.fromkeys(row["source"] for row in rows))
        links = [f"[{Path(p).name}](../../{p})" for p in sources[:3]]
        if len(sources) > 3:
            links.append(f"{len(sources)-3} further sources in the run table")
        md.append(f"| {study} | {len(rows)} | {' · '.join(links)} |")
    md += ["", "## Scope", "", "These are CPU-side replay, preprocessing and storage measurements.",
           "Published aggregates summarize recorded repetitions. Full inputs, raw profiles, failure reports,",
           "and validation records remain in [evidence/](../../evidence). The original 20-match release and",
           "the final eight-capture expansion retain the legacy audit format. Training integration and",
           "player-policy validation are remaining work, as described in the linked study documentation.",
           "", "Regenerate: `bash scripts/reproduce_submission.sh`.", ""]
    (DASH / "README.md").write_text("\n".join(md))

    cards = []
    for title, unit, before, after, source in headline():
        maximum = max(before, after)
        bars = ""
        for label, value in (("Baseline", before), ("Optimized", after)):
            bars += (f'<div class="bar-row"><span>{label}</span><div class="track"><i class="{label.lower()}" '
                     f'style="width:{100*value/maximum:.3f}%"></i></div><strong>{value:,.2f}</strong></div>')
        cards.append(f'<section class="card"><h2>{html.escape(title)}</h2><p>{html.escape(unit)}</p>'
                     f'{bars}<a href="../../{source}">Source measurements</a></section>')
    data = json.dumps(records, ensure_ascii=False).replace("</", "<\\/")
    template = (ROOT / "src/dashboard.html").read_text()
    (DASH / "index.html").write_text(template.replace("<!-- comparators -->", "\n".join(cards))
                                      .replace("<!-- run-data -->", data)
                                      .replace("<!-- count -->", str(len(records))))


def scaling_figure():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    reports = read("evidence/data-06/gcp-scaling.json")["reports"]
    workers = sorted(reports, key=int)
    elapsed = [reports[w]["elapsed_seconds"] / 60 for w in workers]
    peak = [int(reports[w]["resource_profile_end"]["memory.peak"]) / 2**30 for w in workers]
    figure, axes = plt.subplots(1, 2, figsize=(9, 3.7), layout="constrained")
    for ax, values, title, unit in zip(axes, (elapsed, peak),
                                     ("Elapsed time", "Peak batch memory"), ("minutes", "GiB")):
        bars = ax.bar(workers, values, color=["#8baba6", "#64948d", "#0a6f62"], width=.6)
        ax.bar_label(bars, fmt="%.1f", padding=5)
        ax.set(title=title, xlabel="Workers", ylabel=unit, ylim=(0,max(values)*1.24))
        ax.grid(axis="y", color="#d7e3df")
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    figure.suptitle("Same eight replays on one GCE N2 VM", fontweight="bold", fontsize=15)
    figure.savefig(FIGURES / "data06-worker-scaling.png", dpi=170)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figures", action="store_true", help="Regenerate GCP chart using pinned Matplotlib")
    args = parser.parse_args()
    for config in (ROOT / "configs").glob("*.json"):
        data = json.loads(config.read_text())
        for source in data["documentation"] + data["evidence"]:
            assert (ROOT / source).exists(), source
    records = collect()
    write_dashboard(records)
    FIGURES.mkdir(parents=True, exist_ok=True)
    for source, name in [
        ("evidence/data-07/compare-v1/read_speed.png", "data07-read-speed.png"),
        ("evidence/data-07/compare-v1/size.png", "data07-size.png"),
    ]:
        shutil.copyfile(ROOT / source, FIGURES / name)
    if args.figures:
        scaling_figure()
    print(f"Exported {len(records)} source-linked run records to results/dashboard")


if __name__ == "__main__":
    main()
