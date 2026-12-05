"""Field-level scoring of Level 1 extraction against hand-labelled training bills.

The labels in eval/expected/ were written by hand from the five training bills
(KESC_0008 follows the worked example in the guide). They are only used to
measure and tune the extractor; they never feed into the outputs.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .config import Settings
from .extract import extract_bill
from .normalize import LEVEL1_KEYS

LIST_FIELDS = {"charges", "taxes"}


def _eq(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 0.005
    return str(a).strip().lower() == str(b).strip().lower()


def _lines(items) -> Counter:
    return Counter((i["type"], round(float(i["amount"]), 2)) for i in items or [])


def score(pred: dict, gold: dict) -> dict:
    out = {}
    for k in LEVEL1_KEYS:
        if k in LIST_FIELDS:
            p, g = _lines(pred.get(k)), _lines(gold.get(k))
            out[k] = (p == g, f"pred {sorted(p.elements())} | gold {sorted(g.elements())}")
        else:
            out[k] = (_eq(pred.get(k), gold.get(k)), f"pred {pred.get(k)!r} | gold {gold.get(k)!r}")
    return out


def evaluate_folder(bills_dir, expected_dir, settings: Settings, use_cache: bool = True) -> int:
    bills_dir, expected_dir = Path(bills_dir), Path(expected_dir)
    total = right = 0
    for gold_file in sorted(expected_dir.glob("*.json")):
        bid = gold_file.stem
        img = next((p for p in bills_dir.iterdir() if p.stem == bid), None)
        if img is None:
            print(f"{bid}: image not found, skipped")
            continue
        res = extract_bill(img, bid, settings, use_cache=use_cache)
        s = score(res.level1, json.loads(gold_file.read_text()))
        ok = sum(v[0] for v in s.values())
        total += len(s)
        right += ok
        print(f"\n{bid}: {ok}/{len(s)} fields correct (passes: {res.passes})")
        for k, (good, detail) in s.items():
            if not good:
                print(f"  x {k}: {detail}")
    if total:
        print(f"\nOverall: {right}/{total} fields = {100 * right / total:.1f}%")
    return 0
