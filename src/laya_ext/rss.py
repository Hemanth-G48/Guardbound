"""Peak resident-set measurement for the current process (stdlib only)."""

from __future__ import annotations

import resource


def own_peak_rss_mib() -> float:
    """Peak RSS of this process in MiB.

    On Linux ``ru_maxrss`` is inherited across ``fork``, so a child spawned from a
    large parent (for example a pytest process that imported torch) reports the
    parent's peak. ``VmHWM`` in ``/proc/self/status`` is per address space and
    resets at ``exec``, so it is this process's own peak. Falls back to
    ``ru_maxrss`` where ``/proc`` is unavailable.
    """
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
