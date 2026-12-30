"""Abstention threshold loading and PR-based calibration helpers."""
from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path

CALIBRATION_PATH = Path(__file__).resolve().parents[1] / "evals" / "calibration.json"
DEFAULT_THRESHOLD = 0.42
TARGET_PRECISION = 0.90


def load_threshold(provider_name: str | None = None) -> float:
    override = os.getenv("ANSWER_SCORE_THRESHOLD")
    if override:
        return float(override)
    if not CALIBRATION_PATH.exists():
        return DEFAULT_THRESHOLD
    try:
        payload = json.loads(CALIBRATION_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return DEFAULT_THRESHOLD
    if provider_name:
        per_provider = payload.get("thresholds") or {}
        if provider_name in per_provider:
            return float(per_provider[provider_name])
    return float(payload.get("default_threshold", DEFAULT_THRESHOLD))


def calibrate_threshold(
    positive_scores: Sequence[float],
    negative_scores: Sequence[float],
    *,
    target_precision: float = TARGET_PRECISION,
) -> dict:
    """Pick a threshold maximizing recall subject to precision >= target.

    Positive cases are answerable queries (their top-1 retrieval score),
    negative cases are queries that must be declined when no guard fires.
    Returns the full points of the precision/recall curve for transparency.
    """
    raw_values = sorted({round(float(value), 4) for value in (*positive_scores, *negative_scores)})
    candidates: list[float] = []
    if raw_values:
        candidates.append(round(max(0.0, raw_values[0] - 0.01), 4))
        for left, right in zip(raw_values, raw_values[1:]):
            candidates.append(round((left + right) / 2, 4))
        candidates.append(round(raw_values[-1] + 0.01, 4))
    candidates = sorted(set(candidates))
    points: list[dict] = []
    best: dict | None = None
    for threshold in candidates:
        true_positive = sum(1 for score in positive_scores if score >= threshold)
        false_negative = len(positive_scores) - true_positive
        false_positive = sum(1 for score in negative_scores if score >= threshold)
        precision = true_positive / (true_positive + false_positive) if (true_positive + false_positive) else 1.0
        recall = true_positive / len(positive_scores) if positive_scores else 1.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        row = {
            "threshold": threshold,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "false_positive": false_positive,
            "false_negative": false_negative,
        }
        points.append(row)
        if precision >= target_precision and (
            best is None or (recall, precision, threshold) > (best["recall"], best["precision"], best["threshold"])
        ):
            best = row
    if best is None:
        # No threshold reaches the target: fall back to the highest-precision point.
        ranked = sorted(points, key=lambda item: (item["precision"], item["recall"]), reverse=True)
        best = ranked[0] if ranked else {"threshold": DEFAULT_THRESHOLD, "precision": 0.0, "recall": 0.0, "f1": 0.0}
    return {
        "threshold": best["threshold"],
        "target_precision": target_precision,
        "precision_at_threshold": best["precision"],
        "recall_at_threshold": best["recall"],
        "f1_at_threshold": best["f1"],
        "positive_count": len(positive_scores),
        "negative_count": len(negative_scores),
        "curve": points,
    }
