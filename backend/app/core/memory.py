"""Process memory for the logs (production blocker B3: Render's memory graph was blank).

Numbers only (megabytes), never request data. Cheap: one read of /proc/self/status on Linux
(the Docker image); elsewhere the peak from getrusage. A local measurement is NOT what Render
uses: only these lines from the deployed process say that.
"""

import resource
import sys
import time


def snapshot() -> tuple[float | None, float | None]:
    """(current RSS, peak RSS) in MB. Linux: VmRSS / VmHWM. Elsewhere: peak only."""
    current = peak = None
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("VmRSS:"):
                    current = int(line.split()[1]) / 1024
                elif line.startswith("VmHWM:"):
                    peak = int(line.split()[1]) / 1024
    except (OSError, ValueError):
        pass
    if peak is None:
        raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak = raw / 1024 / 1024 if sys.platform == "darwin" else raw / 1024   # bytes vs KB
    return current, peak


def describe() -> str:
    current, peak = snapshot()
    now = "n/a" if current is None else f"{current:.0f}"
    return f"rss_mb={now} peak_mb={peak:.0f}"


class PeakWatcher:
    """Reports the peak only when it has grown by `step_mb` since the last report, and looks at
    most every `interval` seconds: a handful of log lines per day, not one per request."""

    def __init__(self, step_mb: float = 16, interval: float = 10.0, read=snapshot,
                 clock=time.monotonic):
        self.step, self.interval, self.read, self.clock = step_mb, interval, read, clock
        self.last_check = float("-inf")
        self.reported = 0.0

    def check(self) -> str | None:
        now = self.clock()
        if now - self.last_check < self.interval:
            return None
        self.last_check = now
        current, peak = self.read()
        if peak is None or peak < self.reported + self.step:
            return None
        self.reported = peak
        return f"memory peak_mb={peak:.0f} rss_mb={'n/a' if current is None else f'{current:.0f}'}"
