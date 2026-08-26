"""Apply-storm detector for RJDSP LiveProg crash diagnostics.

Parses logcat or breadcrumb output for rapid repeated `apply start`/`apply done`
cycles across multiple Liveprog slots within a short window — the root cause of
the AudioRecord.stop IllegalStateException crash pattern.

The ViPER 2.5.1 crash (AudioRecord.stop:603) is caused by all 4 Liveprog slots
cycling through apply simultaneously. Each apply triggers an AudioRecord
stop/start in RootlessAudioProcessorService. When 4 slots apply in < 2 seconds,
the recorder lands in a disconnected state and throws.

Example input (from logcat or breadcrumbs):
    04:46:45.581 apply start: dsp_liveprog2
    04:46:45.692 apply done: dsp_liveprog2
    04:46:45.692 apply start: dsp_liveprog3
    ...

Output: per-slot counts, inter-slot gaps, storm verdict, and a recommended fix.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


# Patterns for RJDSP Liveprog apply events in logcat / breadcrumb format.
APPLY_START = re.compile(
    r"(\d{2}:\d{2}:\d{2}\.\d{3})\s+(?:.*?\s+)?apply start:\s+dsp_liveprog(\d*)"
)
APPLY_DONE = re.compile(
    r"(\d{2}:\d{2}:\d{2}\.\d{3})\s+(?:.*?\s+)?apply done:\s+dsp_liveprog(\d*)"
)


def _parse_hms(ts: str) -> float:
    """Convert HH:MM:SS.mmm to seconds since midnight."""
    h, m, rest = ts.split(":")
    s, ms = rest.split(".")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


@dataclass
class ApplyEvent:
    slot: int          # 0 means "no slot number" (bare dsp_liveprog), 1-4
    start_ts: float    # seconds
    end_ts: float | None = None  # None = event was a start, end not yet seen
    duration_ms: float | None = None

    @property
    def is_complete(self) -> bool:
        return self.end_ts is not None


@dataclass
class SlotStats:
    slot: int
    apply_count: int = 0
    total_duration_ms: float = 0.0
    events: list[ApplyEvent] = field(default_factory=list)

    @property
    def avg_duration_ms(self) -> float:
        if self.apply_count == 0:
            return 0.0
        return self.total_duration_ms / self.apply_count


@dataclass
class StormReport:
    source: str                     # "logcat", "breadcrumb", "file"
    total_events: int = 0
    earliest_ts: float = 0.0
    latest_ts: float = 0.0
    window_duration_s: float = 0.0
    slot_stats: dict[int, SlotStats] = field(default_factory=dict)
    is_storm: bool = False
    storm_threshold_s: float = 2.0      # window for "storm" classification
    storm_min_applies: int = 3          # minimum applies in window to flag
    active_slots: set[int] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)

    @property
    def slot_count(self) -> int:
        return len(self.active_slots)

    @property
    def total_applies(self) -> int:
        return sum(s.apply_count for s in self.slot_stats.values())

    @property
    def summary(self) -> str:
        if self.is_storm:
            return (
                f"APPLY STORM DETECTED: {self.total_applies} applies across "
                f"{self.slot_count} slots in {self.window_duration_s:.1f}s -- "
                f"AudioRecord crash risk is HIGH"
            )
        if self.slot_count > 1 and self.window_duration_s < 5.0:
            return (
                f"MILD BURST: {self.total_applies} applies across "
                f"{self.slot_count} slots in {self.window_duration_s:.1f}s -- "
                f"monitor but likely stable"
            )
        return (
            f"CLEAN: {self.total_applies} applies across "
            f"{self.slot_count} slot(s) in {self.window_duration_s:.1f}s"
        )


def parse_events(text: str) -> list[ApplyEvent]:
    """Parse apply events from RJDSP log/breadcrumb text.

    Matches pairs of start/done for each slot and returns completed events.
    Unpaired starts (process died mid-apply) are returned without end_ts.
    """
    # Collect all start and done markers with timestamps.
    starts: dict[int, list[float]] = {}   # slot -> [start times]
    dones: dict[int, list[float]] = {}    # slot -> [done times]

    for line in text.splitlines():
        sm = APPLY_START.search(line)
        if sm:
            ts = _parse_hms(sm.group(1))
            slot_raw = sm.group(2)
            slot = int(slot_raw) if slot_raw else 0
            starts.setdefault(slot, []).append(ts)
            continue
        dm = APPLY_DONE.search(line)
        if dm:
            ts = _parse_hms(dm.group(1))
            slot_raw = dm.group(2)
            slot = int(slot_raw) if slot_raw else 0
            dones.setdefault(slot, []).append(ts)

    # Pair starts with their corresponding done timestamps.
    events: list[ApplyEvent] = []
    for slot in sorted(set(starts) | set(dones)):
        slot_starts = sorted(starts.get(slot, []))
        slot_dones = sorted(dones.get(slot, []))
        for i, st in enumerate(slot_starts):
            end = slot_dones[i] if i < len(slot_dones) else None
            ev = ApplyEvent(
                slot=slot,
                start_ts=st,
                end_ts=end,
                duration_ms=(end - st) * 1000.0 if end is not None else None,
            )
            events.append(ev)
        # Leftover dones (no matching start) are unusual — flag them.
        if len(slot_dones) > len(slot_starts):
            for i in range(len(slot_starts), len(slot_dones)):
                events.append(ApplyEvent(
                    slot=slot,
                    start_ts=slot_dones[i] - 0.1,  # approximate
                    end_ts=slot_dones[i],
                    duration_ms=100.0,
                ))

    events.sort(key=lambda e: e.start_ts)
    return events


def analyze(events: list[ApplyEvent],
            storm_threshold_s: float = 2.0,
            storm_min_applies: int = 3,
            source: str = "unknown") -> StormReport:
    """Analyze a list of apply events for storm patterns.

    A "storm" is defined as N or more apply events across 2+ slots within
    a time window of `storm_threshold_s` seconds. The ViPER crash typically
    occurs when 4 slots apply 3-5 times each in under 2 seconds.
    """
    if not events:
        return StormReport(source=source, warnings=["No apply events found"])

    report = StormReport(
        source=source,
        total_events=len(events),
        earliest_ts=events[0].start_ts,
        latest_ts=events[-1].start_ts if events[-1].end_ts is None else events[-1].end_ts,
        storm_threshold_s=storm_threshold_s,
        storm_min_applies=storm_min_applies,
    )
    report.window_duration_s = report.latest_ts - report.earliest_ts

    # Collect per-slot stats.
    for ev in events:
        slot = ev.slot
        report.active_slots.add(slot)
        if slot not in report.slot_stats:
            report.slot_stats[slot] = SlotStats(slot=slot)
        stats = report.slot_stats[slot]
        stats.apply_count += 1
        stats.events.append(ev)
        if ev.duration_ms is not None:
            stats.total_duration_ms += ev.duration_ms

    # Check for storm: multiple slots applying rapidly.
    if report.slot_count < 2:
        report.warnings.append(
            f"Only {report.slot_count} slot(s) active — storm requires 2+ slots"
        )
        return report

    # Scan for dense clusters of events within storm_threshold_s.
    cluster_applies = 0
    cluster_slots: set[int] = set()
    cluster_start = events[0].start_ts
    cluster_end = cluster_start

    for ev in events:
        effective_ts = ev.end_ts if ev.end_ts else ev.start_ts
        if effective_ts - cluster_start <= storm_threshold_s:
            cluster_applies += 1
            cluster_slots.add(ev.slot)
            cluster_end = effective_ts
        else:
            # Cluster ended — check if it was a storm.
            if (cluster_applies >= storm_min_applies
                    and len(cluster_slots) >= 2):
                report.is_storm = True
                report.warnings.append(
                    f"Dense cluster: {cluster_applies} applies across "
                    f"{len(cluster_slots)} slots in "
                    f"{cluster_end - cluster_start:.2f}s "
                    f"(starting {cluster_start:.3f})"
                )
            # Start new cluster.
            cluster_start = ev.start_ts
            cluster_applies = 1
            cluster_slots = {ev.slot}
            cluster_end = effective_ts

    # Final cluster check.
    if (cluster_applies >= storm_min_applies
            and len(cluster_slots) >= 2
            and cluster_end - cluster_start <= storm_threshold_s):
        report.is_storm = True
        report.warnings.append(
            f"Dense cluster: {cluster_applies} applies across "
            f"{len(cluster_slots)} slots in "
            f"{cluster_end - cluster_start:.2f}s "
            f"(starting {cluster_start:.3f})"
        )

    # Check for incomplete events (crash mid-apply).
    incomplete = [e for e in events if not e.is_complete]
    if incomplete:
        report.warnings.append(
            f"{len(incomplete)} incomplete apply event(s) — possible crash mid-apply"
        )
        for ev in incomplete:
            report.warnings.append(
                f"  Slot {ev.slot}: start at {ev.start_ts:.3f}, no done marker"
            )

    # Cross-slot gap analysis.
    for i in range(len(events) - 1):
        gap = events[i + 1].start_ts - (events[i].end_ts or events[i].start_ts)
        if gap < 0.01 and events[i].slot != events[i + 1].slot:
            report.warnings.append(
                f"Near-simultaneous apply: slot {events[i].slot} done -> "
                f"slot {events[i + 1].slot} start in {gap * 1000:.1f} ms"
            )

    return report


def format_report(report: StormReport) -> str:
    """Format a StormReport as a readable Markdown text block."""
    lines = [
        "# Apply-Storm Analysis",
        "",
        f"**Source:** {report.source}",
        f"**Verdict:** {report.summary}",
        "",
        "## Event Summary",
        "",
        f"| Metric | Value |",
        f"|---|---|",
        f"| Total apply events | {report.total_applies} |",
        f"| Active slots | {', '.join(f'slot {s}' for s in sorted(report.active_slots))} |",
        f"| Time window | {report.window_duration_s:.2f}s |",
        f"| Storm detected | {'**YES** [!]' if report.is_storm else 'No'} |",
        "",
    ]

    # Per-slot table.
    if report.slot_stats:
        lines += [
            "## Per-Slot Stats",
            "",
            "| Slot | Applies | Avg Duration | Total Time |",
            "|------|---------|-------------|------------|",
        ]
        for slot in sorted(report.slot_stats):
            s = report.slot_stats[slot]
            label = f"dsp_liveprog" if slot == 0 else f"dsp_liveprog{slot}"
            lines.append(
                f"| {label:12s} | {s.apply_count} | {s.avg_duration_ms:.0f} ms | "
                f"{s.total_duration_ms:.0f} ms |"
            )
        lines.append("")

    # Timeline.
    if report.total_events > 0:
        lines += [
            "## Timeline",
            "",
            "```",
        ]
        for ev in sorted(report.slot_stats.values(), key=lambda s: s.slot):
            for e in ev.events:
                label = f"slot {e.slot}" if e.slot else "slot 0"
                if e.is_complete:
                    lines.append(
                        f"{label:8s}  {e.start_ts:.3f} -> {e.end_ts:.3f}  "
                        f"({e.duration_ms:.0f} ms)"
                    )
                else:
                    lines.append(
                        f"{label:8s}  {e.start_ts:.3f} -> ???  INCOMPLETE [!]"
                    )
        lines += ["```", ""]

    # Warnings.
    if report.warnings:
        lines += [
            "## Warnings",
            "",
        ]
        for w in report.warnings:
            lines.append(f"- {w}")
        lines.append("")

    # Recommendations.
    lines += [
        "## Recommendations",
        "",
    ]
    if report.is_storm:
        lines += [
            "**URGENT**: Disable all but one Liveprog slot to prevent "
            "AudioRecord crash.",
            "",
            "```bash",
            "# On device, force-stop the V4A process first:",
            "adb shell am force-stop me.timschneeberger.rootlessjamesdsp.v4a",
            "",
            "# Then edit liveprog preferences to keep only slot 1:",
            "# Set dsp_liveprog2, dsp_liveprog3, dsp_liveprog4 enable=false",
            "",
            "# Relaunch:",
            "adb shell monkey -p me.timschneeberger.rootlessjamesdsp.v4a 1",
            "```",
            "",
            "Multiple active Liveprog slots trigger parallel AudioRecord "
            "stop/start cycles. With 4 slots, each parameter change causes "
            "4x sequential apply -> AudioRecord.stop() -> AudioRecord.start(). "
            "If any stop() lands on an already-stopped recorder, it throws "
            "IllegalStateException and crashes the process.",
        ]
    elif report.slot_count > 1:
        lines += [
            "Consider reducing to a single Liveprog slot for stability.",
            "Multiple slots increase apply-storm risk on parameter changes.",
        ]
    else:
        lines += [
            "Single slot active — no storm risk. Ensure other slots stay "
            "disabled to prevent future issues.",
        ]
    lines.append("")

    return "\n".join(lines)


def check_device(serial: str | None = None,
                 lines: int = 500) -> StormReport | None:
    """Pull crash-relevant logcat lines from a device and analyze them.

    Returns None if the device is not reachable or ADB is not available.
    """
    import subprocess
    import os

    adb = ["adb"]
    if serial:
        adb += ["-s", serial]
    adb += ["shell", "logcat", "-d", "-v", "time"]

    try:
        env = dict(os.environ)
        env["MSYS_NO_PATHCONV"] = "1"
        env["MSYS2_ARG_CONV_EXCL"] = "*"
        r = subprocess.run(
            adb,
            capture_output=True, text=True, timeout=20, env=env,
        )
        if r.returncode != 0:
            return StormReport(
                source=f"device:{serial or 'default'}",
                warnings=[f"adb failed: {r.stderr.strip()}"],
            )
    except FileNotFoundError:
        return StormReport(
            source="device",
            warnings=["adb not found — is the Android SDK installed?"],
        )
    except Exception as e:
        return StormReport(
            source=f"device:{serial or 'default'}",
            warnings=[f"adb error: {e}"],
        )

    # Filter to RJDSP apply lines.
    relevant = "\n".join(
        line for line in r.stdout.splitlines()
        if "apply start: dsp_liveprog" in line
        or "apply done: dsp_liveprog" in line
        or "AudioRecord" in line
        or "IllegalStateException" in line
        or "FATAL" in line
    )[-lines:]

    events = parse_events(relevant)
    return analyze(events, source=f"device:{serial or 'default'}")