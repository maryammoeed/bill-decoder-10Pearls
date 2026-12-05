"""Level 1: read a bill image into the Level 1 JSON (plus extra facts for Level 2).

Pipeline per bill:
  1. Prepare the image (EXIF fix, full view + two zoomed halves).
  2. The vision model transcribes the bill into a raw, as-printed JSON (one call).
  3. Python normalizes it into the exact Level 1 schema (numbers, signs, dates, enums).
  4. Consistency checks. If any fail, the model re-reads the bill with the failed
     checks pointed out; the reading that passes more checks is kept.
Results are cached on disk by image hash + model + prompt version.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import prompts
from .config import Settings, get_settings
from .imaging import ImageError, load_image, prepare_parts
from .llm import LLM, LLMError, ToolSpec
from .normalize import (
    normalize_history, parse_amount, parse_month, to_level1, _clean_str,
)
from .validate import failed, run_checks

PROMPT_VERSION = hashlib.sha256(
    (prompts.EXTRACTION_SYSTEM + json.dumps(prompts.BILL_SCHEMA, sort_keys=True) + prompts.VERIFY_USER).encode()
).hexdigest()[:10]


class NotABillError(ValueError):
    pass


@dataclass
class BillResult:
    bill_id: str
    level1: dict
    extras: dict
    checks: list[dict]
    passes: int
    raw: dict = field(repr=False, default_factory=dict)

    def to_dict(self) -> dict:
        return {"bill_id": self.bill_id, "level1": self.level1, "extras": self.extras,
                "checks": self.checks, "passes": self.passes, "raw": self.raw}

    @classmethod
    def from_dict(cls, d: dict) -> "BillResult":
        return cls(d["bill_id"], d["level1"], d["extras"], d["checks"], d["passes"], d.get("raw", {}))


def _submit_tool() -> ToolSpec:
    return ToolSpec("submit_bill", "Submit the complete transcription of the bill.", prompts.BILL_SCHEMA)


def _read(llm: LLM, parts, bill_id: str, previous: dict | None = None, failed_checks=None) -> dict:
    if previous is None:
        text = prompts.EXTRACTION_USER.format(bill_id=bill_id)
        purpose = f"extract:{bill_id}"
    else:
        text = prompts.VERIFY_USER.format(
            bill_id=bill_id,
            failed="\n".join(f"- {c['name']}: {c['detail']}" for c in failed_checks),
            previous=json.dumps(previous, ensure_ascii=False, indent=1),
        )
        purpose = f"verify:{bill_id}"
    return llm.run_tools(system=prompts.EXTRACTION_SYSTEM, text=text, images=parts,
                         tools=[_submit_tool()], final_tool="submit_bill", purpose=purpose,
                         max_turns=3, max_tokens=12000)


def build_extras(raw: dict, level1: dict) -> dict:
    """Facts beyond Level 1 that Level 2 questions need (history, FPA, late fees...)."""
    def lst(key):
        v = raw.get(key)
        return v if isinstance(v, list) else []

    return {
        "tariff_category": _clean_str(raw.get("tariff_category")),
        "customer_type_or_status": _clean_str(raw.get("customer_type_or_status")),
        "meter_registers": [
            {"label": _clean_str(r.get("label")), "mf": parse_amount(r.get("mf")),
             "previous": parse_amount(r.get("previous")), "current": parse_amount(r.get("current")),
             "units": parse_amount(r.get("units"))}
            for r in lst("meter_registers") if isinstance(r, dict)
        ],
        "late_payment": [
            {"period": _clean_str(r.get("period")), "surcharge": parse_amount(r.get("surcharge")),
             "payable": parse_amount(r.get("payable"))}
            for r in lst("late_payment") if isinstance(r, dict)
        ],
        "fpa": [
            {"amount": parse_amount(r.get("amount")), "reference_month": parse_month(r.get("reference_month")),
             "units": parse_amount(r.get("units")), "rate": parse_amount(r.get("rate")),
             "source": _clean_str(r.get("source"))}
            for r in lst("fpa") if isinstance(r, dict)
        ],
        "charge_lines": [
            {"label": _clean_str(r.get("label")), "type": r.get("type"), "amount": parse_amount(r.get("amount"))}
            for r in lst("charges") if isinstance(r, dict)
        ],
        "tax_lines": [
            {"label": _clean_str(r.get("label")), "type": r.get("type"), "amount": parse_amount(r.get("amount"))}
            for r in lst("taxes") if isinstance(r, dict)
        ],
        "other_dues": [
            {"label": _clean_str(r.get("label")), "amount": parse_amount(r.get("amount"))}
            for r in lst("other_dues") if isinstance(r, dict)
        ],
        "net_metering_indicators": [s for s in (_clean_str(x) for x in lst("net_metering_indicators")) if s],
        "history": normalize_history(lst("history")),
        "printed_facts": [
            {"label": _clean_str(r.get("label")), "value": _clean_str(r.get("value"))}
            for r in lst("printed_facts") if isinstance(r, dict)
        ],
        "messages": [s for s in (_clean_str(x) for x in lst("messages")) if s],
        "redacted_or_unreadable": [s for s in (_clean_str(x) for x in lst("redacted_or_unreadable")) if s],
        "observations": _clean_str(raw.get("observations")),
    }


def _finish(raw: dict, bill_id: str) -> tuple[dict, list]:
    l1 = to_level1(raw, bill_id)
    return l1, run_checks(l1)


def extract_bill(
    image: str | Path | bytes,
    bill_id: str,
    settings: Settings | None = None,
    llm: LLM | None = None,
    use_cache: bool = True,
    progress=None,
) -> BillResult:
    settings = settings or get_settings()
    img = load_image(image)  # raises ImageError with a readable message
    image_bytes = image if isinstance(image, (bytes, bytearray)) else Path(image).read_bytes()
    key = hashlib.sha256(image_bytes + f"|{settings.label}|{PROMPT_VERSION}|{settings.image_tiles}|{settings.verify_pass}".encode()).hexdigest()[:16]
    cache_file = Path(settings.cache_dir) / "extract" / f"{bill_id}_{key}.json"
    if use_cache and cache_file.exists():
        cached = BillResult.from_dict(json.loads(cache_file.read_text(encoding="utf-8")))
        if cached.raw:  # re-apply the (deterministic) rules, so rule fixes need no new model call
            l1, checks = _finish(cached.raw, bill_id)
            cached = BillResult(bill_id, l1, build_extras(cached.raw, l1), [c.as_dict() for c in checks],
                                cached.passes, cached.raw)
        return cached

    llm = llm or LLM(settings)
    parts = prepare_parts(img, tiles=settings.image_tiles)
    _note(progress, "Reading the bill...")
    raw = _read(llm, parts, bill_id)
    if raw.get("is_electricity_bill") is False:
        raise NotABillError("This image does not look like a KE, LESCO or IESCO electricity bill.")
    l1, checks = _finish(raw, bill_id)
    passes = 1

    bad = failed(checks)
    if settings.verify_pass and bad:
        _note(progress, f"{len(bad)} consistency check(s) failed, re-reading the bill...")
        try:
            raw2 = _read(llm, parts, bill_id, previous=raw, failed_checks=[c.as_dict() for c in bad])
            l1b, checks2 = _finish(raw2, bill_id)
            passes = 2
            if len(failed(checks2)) <= len(bad):  # keep the second look unless it is worse
                raw, l1, checks = raw2, l1b, checks2
        except LLMError:
            pass  # keep the first reading if the verification call fails

    result = BillResult(bill_id, l1, build_extras(raw, l1), [c.as_dict() for c in checks], passes, raw)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def _note(progress, msg: str) -> None:
    if progress:
        try:
            progress(msg)
        except Exception:
            pass


__all__ = ["extract_bill", "BillResult", "ImageError", "NotABillError", "LLMError", "build_extras"]