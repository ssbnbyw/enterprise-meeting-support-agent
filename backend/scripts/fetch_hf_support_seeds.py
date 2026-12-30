"""Fetch open customer-support seed data from Hugging Face.

Source dataset:
  bitext/Bitext-customer-support-llm-chatbot-training-dataset
  licence: CDLA-Sharing-1.0 (see HF dataset card)
  API: https://datasets-server.huggingface.co/rows

The snapshot is used as an out-of-scope robustness seed for the fixed
evaluation set (real customer-support utterances that are outside the meeting
recording / transcript domain). It is never presented as meeting-support data.

Usage:
  uv run python scripts/fetch_hf_support_seeds.py
  uv run python scripts/fetch_hf_support_seeds.py --sample-size 240
"""
from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

DATASET_ID = "bitext/Bitext-customer-support-llm-chatbot-training-dataset"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
API_URL = "https://datasets-server.huggingface.co/rows"
TOTAL_ROWS = 26872
OUTPUT = Path(__file__).resolve().parents[1] / "app" / "data" / "hf_bitext_support_seeds.json"


def fetch_rows(offset: int, length: int) -> list[dict]:
    query = urllib.parse.urlencode(
        {"dataset": DATASET_ID, "config": "default", "split": "train", "offset": offset, "length": length}
    )
    with urllib.request.urlopen(f"{API_URL}?{query}", timeout=60) as response:
        payload = json.load(response)
    rows = []
    for item in payload.get("rows", []):
        row = item["row"]
        rows.append(
            {
                "row_idx": item["row_idx"],
                "flags": row.get("flags", ""),
                "instruction": row.get("instruction", "").strip(),
                "category": row.get("category", ""),
                "intent": row.get("intent", ""),
                "response_preview": (row.get("response") or "").strip()[:160],
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample-size", type=int, default=240)
    parser.add_argument("--pages", type=int, default=6)
    parser.add_argument("--page-length", type=int, default=100)
    args = parser.parse_args()

    stride = TOTAL_ROWS // args.pages
    fetched: list[dict] = []
    for index in range(args.pages):
        offset = index * stride
        fetched.extend(fetch_rows(offset, args.page_length))

    # Keep rows with clean, reasonably sized utterances, stratified by category.
    clean = [
        row for row in fetched
        if 12 <= len(row["instruction"]) <= 140 and "{{" not in row["instruction"]
    ]
    by_category: dict[str, list[dict]] = {}
    for row in clean:
        by_category.setdefault(row["category"], []).append(row)
    sampled: list[dict] = []
    per_category = max(1, args.sample_size // max(1, len(by_category)))
    for category in sorted(by_category):
        sampled.extend(by_category[category][:per_category])
    sampled = sampled[: args.sample_size]
    categories = Counter(row["category"] for row in fetched)
    snapshot = {
        "dataset_id": DATASET_ID,
        "dataset_url": DATASET_URL,
        "license": "CDLA-Sharing-1.0",
        "split": "train",
        "total_rows": TOTAL_ROWS,
        "fetched_rows": len(fetched),
        "sampled_rows": len(sampled),
        "offsets": [index * stride for index in range(args.pages)],
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "category_distribution": dict(sorted(categories.items())),
        "usage_note": (
            "Sampled real customer-support utterances from Hugging Face used only as "
            "out-of-scope robustness seeds for evaluation; not meeting-support knowledge."
        ),
        "rows": sampled,
    }
    OUTPUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "fetched": len(fetched), "sampled": len(sampled),
                      "categories": len(categories)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
