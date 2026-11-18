# Local capture dashboard

Open **http://localhost:8787** in Windows or WSL. The dashboard is read-only and runs independently of the chat. The capture queue continues processing all twenty matches, validating, archiving and pushing each, then producing corpus/statistics reports and verifying a fresh GitHub restoration.

The browser refreshes once every 60 seconds while its tab is visible. Hidden tabs and the pause button stop browser polling. The server caches snapshots for at least 60 seconds across all browser requests, so manual refreshes and multiple tabs cannot increase filesystem sampling frequency. Completed batches stop automatic polling.

Each sample reads small status/profile/publication JSON files and at most the last 128 KiB of the driver log. Only the active capture's binary record headers are inspected, incrementally, with a 0.2-second/20,000-record work limit per sample. No states are decoded, decompressed or hashed. Diagnostic event metadata supplements approximate frame progress. The completed-frame profile replaces estimates once available. Published counts come from the queue's verified GitHub checkpoint records; local validation and publication are displayed separately.

The dashboard binds to loopback only and exposes only `/` and `/api/status`, not repository files or capture data. Its separate user service is capped at 128 MiB RAM, no swap and 10% of one CPU core, with nice 15 and idle I/O. Capture limits remain three CPU cores and 8 GiB RAM, one heavy stage at a time.

```bash
systemd-run --user --unit=hpml-capture-dashboard --collect --service-type=exec \
  --property="WorkingDirectory=$PWD" --property=MemoryMax=128M \
  --property=MemorySwapMax=0 --property=CPUQuota=10% --property=Nice=15 \
  --property=IOSchedulingClass=idle --property=OOMScoreAdjust=500 \
  python3 -u scripts/serve_capture_dashboard.py --port 8787 --interval 60
```

Inspect services with `systemctl --user status hpml-data05-native-v1 hpml-capture-dashboard`. Stop just the dashboard with `systemctl --user stop hpml-capture-dashboard`; this leaves captures running. No language model is used by either service. Services remain running after the assistant stops, until they finish, are stopped, or WSL shuts down. Failure status is shown without automatically restarting an engine or discarding data.
