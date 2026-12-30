"""Minimal in-process metrics registry rendered in Prometheus text format."""
from __future__ import annotations

import threading
from collections import defaultdict

_LOCK = threading.Lock()
_COUNTERS: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
_HISTOGRAMS: dict[tuple[str, tuple[tuple[str, str], ...]], dict] = {}
BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _key(labels: dict[str, str] | None) -> tuple[tuple[str, str], ...]:
    if not labels:
        return ()
    return tuple(sorted((str(key), str(value)) for key, value in labels.items()))


def inc(name: str, amount: float = 1.0, *, labels: dict[str, str] | None = None) -> None:
    with _LOCK:
        _COUNTERS[(name, _key(labels))] += amount


def observe(name: str, value: float, *, labels: dict[str, str] | None = None) -> None:
    key = (name, _key(labels))
    with _LOCK:
        entry = _HISTOGRAMS.get(key)
        if entry is None:
            entry = {"count": 0, "sum": 0.0, "buckets": [0 for _ in BUCKETS]}
            _HISTOGRAMS[key] = entry
        entry["count"] += 1
        entry["sum"] += value
        for index, bound in enumerate(BUCKETS):
            if value <= bound:
                entry["buckets"][index] += 1


def gauge_value(name: str) -> float | None:
    with _LOCK:
        return _COUNTERS.get((name, ()))


def set_gauge(name: str, value: float, *, labels: dict[str, str] | None = None) -> None:
    with _LOCK:
        _COUNTERS[(name, _key(labels))] = value


def _render_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    body = ",".join(f'{key}="{value.replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))}"' for key, value in labels)
    return "{" + body + "}"


def render_prometheus() -> str:
    lines: list[str] = []
    with _LOCK:
        counters = sorted(_COUNTERS.items(), key=lambda item: (item[0][0], item[0][1]))
        histograms = sorted(_HISTOGRAMS.items(), key=lambda item: (item[0][0], item[0][1]))
    for (name, labels), value in counters:
        metric = name if name.endswith(("_total", "_info")) or not name.endswith("_count") else name.replace("_count", "_total")
        lines.append(f"# TYPE {metric} gauge")
        lines.append(f"{metric}{_render_labels(labels)} {value}")
    for (name, labels), entry in histograms:
        base_labels = list(labels)
        lines.append(f"# TYPE {name} histogram")
        cumulative = 0
        for bound, bucket_count in zip(BUCKETS, entry["buckets"]):
            cumulative = bucket_count
            le = _render_labels(tuple(sorted([*base_labels, ("le", str(bound))])))
            lines.append(f"{name}_bucket{le} {cumulative}")
        le_inf = _render_labels(tuple(sorted([*base_labels, ("le", "+Inf")])))
        lines.append(f"{name}_bucket{le_inf} {entry['count']}")
        lines.append(f"{name}_sum{_render_labels(labels)} {round(entry['sum'], 6)}")
        lines.append(f"{name}_count{_render_labels(labels)} {entry['count']}")
    return "\n".join(lines) + ("\n" if lines else "")


def reset_metrics() -> None:
    with _LOCK:
        _COUNTERS.clear()
        _HISTOGRAMS.clear()
