"""Fail closed unless workstation captures have the agreed per-job limits."""
import os
from pathlib import Path
import subprocess

MAX_MEMORY_BYTES = 8 * 1024 ** 3


def validate_profile(profile, max_cpu=1.5):
    if max_cpu not in (1.5, 3.0):
        raise ValueError('Unsupported capture CPU policy')
    if profile['memory_max'] == 'max' or int(profile['memory_max']) > MAX_MEMORY_BYTES:
        raise ValueError('DATA-05 requires a per-job memory cap of at most 8 GiB')
    if profile['swap_max'] != '0':
        raise ValueError('DATA-05 capture swap must be disabled for this job')
    quota, period = profile['cpu_max'].split()
    if quota == 'max' or int(quota) > max_cpu * int(period):
        raise ValueError(f'DATA-05 requires a per-job CPU quota of at most {100*max_cpu:g}%')
    if profile['nice'] < 10 or not profile['io_priority'].startswith('idle'):
        raise ValueError('DATA-05 captures require niceness >=10 and idle I/O priority')
    if profile.get('oom_score_adj', 0) < 500:
        raise ValueError('The capture job must be preferred over foreground applications if global OOM occurs')
    return profile


def resource_profile():
    group = next(line.split(':', 2)[2].strip() for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
    root = Path('/sys/fs/cgroup') / group.lstrip('/')
    result = {'group': group, 'memory_max': (root / 'memory.max').read_text().strip(),
              'swap_max': (root / 'memory.swap.max').read_text().strip(),
              'cpu_max': (root / 'cpu.max').read_text().strip(),
              'nice': os.getpriority(os.PRIO_PROCESS, 0),
              'oom_score_adj': int(Path('/proc/self/oom_score_adj').read_text()),
              'io_priority': subprocess.check_output(['/usr/bin/ionice', '-p', str(os.getpid())], text=True).strip()}
    for filename in ('memory.current', 'memory.peak', 'memory.events'):
        if (root / filename).exists():
            result[filename] = (root / filename).read_text().strip()
    return result


def require_capture_budget(max_cpu=1.5):
    try:
        profile = validate_profile(resource_profile(), max_cpu)
        available = next(int(line.split()[1]) * 1024 for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))
        if available < 12 * 1024 ** 3:
            raise ValueError('Less than 12 GiB remains available for the foreground/host; do not start another capture')
        profile['host_mem_available_bytes'] = available
        return profile
    except (OSError, StopIteration, ValueError) as error:
        raise RuntimeError('Capture limits are not active. Start the serial pipeline with the documented limited user service; do not run an unbounded capture.') from error
