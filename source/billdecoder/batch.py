"""Run the solution on a folder of bills and fill in level1.csv / level2.csv from the templates."""
from __future__ import annotations

import csv
import json
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .answer import answer_questions
from .config import Settings, get_settings
from .extract import BillResult, extract_bill
from .imaging import SUPPORTED
from .llm import LLM
from .normalize import LEVEL1_KEYS, provider_from_bill_id

Progress = Callable[[str], None]


@dataclass
class BatchReport:
    level1_path: Path
    level2_path: Path
    bills: int = 0
    questions: int = 0
    errors: dict[str, str] = field(default_factory=dict)
    failed_checks: dict[str, list[str]] = field(default_factory=dict)


def find_image(bills_dir: Path, bill_id: str) -> Path | None:
    for p in sorted(bills_dir.iterdir()):
        if p.stem == bill_id and p.suffix.lower() in SUPPORTED:
            return p
    return None


def _read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def empty_level1(bill_id: str) -> dict:
    d = {k: None for k in LEVEL1_KEYS}
    d.update({"provider": provider_from_bill_id(bill_id), "charges": [], "taxes": []})
    return d


def level1_json(level1: dict) -> str:
    return json.dumps(level1, ensure_ascii=False, separators=(",", ":"))


def run_batch(
    bills_dir: str | Path,
    templates_dir: str | Path,
    out_dir: str | Path,
    settings: Settings | None = None,
    progress: Progress | None = None,
    use_cache: bool = True,
) -> BatchReport:
    settings = settings or get_settings()
    bills_dir, templates_dir, out_dir = Path(bills_dir), Path(templates_dir), Path(out_dir)
    say = progress or (lambda m: None)
    for p in (bills_dir, templates_dir / "level1.csv", templates_dir / "level2.csv"):
        if not p.exists():
            raise FileNotFoundError(f"Not found: {p}")

    f1, rows1 = _read_csv(templates_dir / "level1.csv")
    f2, rows2 = _read_csv(templates_dir / "level2.csv")
    report = BatchReport(out_dir / "level1.csv", out_dir / "level2.csv")
    llm = LLM(settings)
    answer_llm = LLM(settings.for_answers()) if settings.answer_model != settings.model else llm

    bill_ids = list(OrderedDict.fromkeys([r["bill_id"] for r in rows1] + [r["bill_id"] for r in rows2]))
    images: dict[str, Path] = {}
    for bid in bill_ids:
        img = find_image(bills_dir, bid)
        if img is None:
            report.errors[bid] = f"no image file for this bill (expected {bid}.png or {bid}.jpg)"
        else:
            images[bid] = img

    # ---- Level 1 (parallel)
    results: dict[str, BillResult] = {}
    say(f"Extracting {len(images)} bills with {settings.label}...")
    with ThreadPoolExecutor(max_workers=settings.max_workers) as pool:
        futs = {pool.submit(extract_bill, path, bid, settings, llm, use_cache): bid for bid, path in images.items()}
        for fut in as_completed(futs):
            bid = futs[fut]
            try:
                results[bid] = fut.result()
                bad = [c["name"] for c in results[bid].checks if not c["ok"]]
                if bad:
                    report.failed_checks[bid] = bad
                say(f"  extracted {bid}" + (f" (checks not passing: {', '.join(bad)})" if bad else ""))
            except Exception as exc:
                report.errors[bid] = str(exc)
                say(f"  FAILED {bid}: {exc}")

    for r in rows1:
        res = results.get(r["bill_id"])
        r["json"] = level1_json(res.level1 if res else empty_level1(r["bill_id"]))
    _write_csv(report.level1_path, f1, rows1)
    report.bills = len(rows1)
    say(f"Wrote {report.level1_path}")

    # ---- Level 2 (one model conversation per bill, all its questions together)
    by_bill: dict[str, list[dict]] = OrderedDict()
    for r in rows2:
        by_bill.setdefault(r["bill_id"], []).append(r)

    def work(bid: str) -> tuple[str, dict[str, str]]:
        qs = [(r["question_id"], r["question"]) for r in by_bill[bid]]
        if bid not in results:
            why = report.errors.get(bid, "the bill could not be read")
            return bid, {qid: f"I couldn't read this bill, so I can't answer this question ({why})." for qid, _ in qs}
        return bid, answer_questions(results[bid], qs, images.get(bid), settings, answer_llm, use_cache)

    say(f"Answering {len(rows2)} questions...")
    answers: dict[str, dict[str, str]] = {}
    with ThreadPoolExecutor(max_workers=settings.max_workers) as pool:
        futs = [pool.submit(work, bid) for bid in by_bill]
        for fut in as_completed(futs):
            try:
                bid, ans = fut.result()
                answers[bid] = ans
                say(f"  answered {bid}")
            except Exception as exc:
                say(f"  FAILED answering: {exc}")
    for r in rows2:
        ans = answers.get(r["bill_id"], {}).get(r["question_id"])
        if not ans:
            report.errors.setdefault(r["bill_id"], "Answering failed")
            ans = "I couldn't produce an answer for this question because the model call failed."
        r["answer"] = ans
    _write_csv(report.level2_path, f2, rows2)
    report.questions = len(rows2)
    say(f"Wrote {report.level2_path}")
    return report