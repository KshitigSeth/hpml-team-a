# Workstation capture resource controls

The user reported WSL/VSCode disconnections during the initial two-worker run. The exact cause was not established. Seven completed captures remain valid; incomplete attempts are retained separately and are never counted as completed matches.

The remaining pipeline uses one worker and executes engine playback, joining/validation, statistics and compression serially. The raw-data auditor now keeps a byte-offset index and one decoded state rather than all predecessor payloads. On the existing 1.0 GB pilot deliverables, the revised audit produced the same saved result and used 42,840 KiB peak RSS; see [the measurement](../../evidence/data-05/completion/bounded-audit-metrics.json) and [raw-audit comparison](../../evidence/data-05/completion/bounded-audit-check.json).

## Per-job limits

- Kernel cgroup memory limit: 8 GiB, including the job's cache; swap limit: zero.
- CPU quota: 150% (1.5 cores), with niceness 10 and idle I/O scheduling.
- Positive OOM score adjustment 500 so the background job is preferred over ordinary foreground processes if global memory exhaustion occurs.
- At least 12 GiB available Linux memory is required before beginning another match.
- A process-held file lock prevents a second batch pipeline from starting.
- The pipeline stops after a failed stage instead of automatically launching more heavy jobs.
- New match runs have a four-hour wall-clock limit per measured stage. This accommodates unit-heavy matches under the low CPU quota; it does not change memory, swap, CPU or I/O limits. A running process retains its original timeout.

The limits apply only to this temporary user service. They do not change global WSL settings or other applications' limits. [The initial probe](../../evidence/data-05/completion/resource-limit-probe.json) records actual kernel values. The running pipeline saves its full profile in `evidence/data-05/completion/resource-profile.json` and each new capture's manifest.

## Start and inspect

From the repository root on the prepared Linux/WSL host:

```bash
systemd-run --user --unit=hpml-data05-capture --collect --service-type=exec \
  --property="WorkingDirectory=$PWD" \
  --property=MemoryMax=8G --property=MemorySwapMax=0 \
  --property=CPUQuota=150% --property=Nice=10 \
  --property=IOSchedulingClass=idle --property=OOMScoreAdjust=500 \
  --property=OOMPolicy=stop \
  --property="StandardOutput=append:$PWD/output/data-05/pipeline.log" \
  --property=StandardError=inherit \
  /usr/bin/env python3 -u scripts/run_data05_release.py --workers 1 --order longest-first

systemctl --user show hpml-data05-capture.service \
  -p ActiveState -p SubState -p MainPID -p MemoryCurrent -p CPUUsageNSec -p Result
```

The service continues independently of the editor connection. To stop this workload, use `systemctl --user stop hpml-data05-capture.service`; partial files remain identifiable and are not treated as completed data. Inspect any incomplete attempt before retrying. Original completed captures and published artifacts must not be overwritten.

After each completed match, the same limited service verifies its archive-part checksums, commits only that match's manifest/data/reports, pushes `team-a` and verifies the remote commit before starting another engine. Git packing uses one thread and no delta-search window. Unrelated staged files or a failed push stop the pipeline. Thus a later VM restart does not leave completed match data only on the workstation. The full release index and final acceptance report remain pending until all 20 matches pass.

The capture entry points reject unbounded execution and reject `--workers 2`. Lightweight offline loading/restoration remains separate and does not require these Linux capture controls.
