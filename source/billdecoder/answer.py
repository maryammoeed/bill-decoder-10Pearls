"""Level 2: answer customer questions about one bill, grounded in that bill."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import prompts
from .calculator import calculate_tool
from .config import Settings, get_settings
from .derived import compute
from .extract import BillResult
from .imaging import load_image, prepare_parts
from .llm import LLM, LLMError, ToolSpec

FALLBACK = "I couldn't produce a reliable answer to this question from the bill."


def scrub_pii(text: str) -> str:
    """Last-line defence: remove ID-like numbers (CNIC, reference/account numbers)."""
    text = re.sub(r"\b\d{5}-\d{7}-\d\b", "[redacted]", text)                       # CNIC
    text = re.sub(r"\b(?:\d-?){10,}\d\b", "[redacted]", text)                        # 11+ digit IDs
    return text


def bill_facts(result: BillResult) -> dict:
    ex = result.extras
    return {
        "level1": result.level1,
        "tariff_category": ex.get("tariff_category"),
        "customer_type_or_status": ex.get("customer_type_or_status"),
        "charge_lines_as_printed": ex.get("charge_lines"),
        "tax_lines_as_printed": ex.get("tax_lines"),
        "meter_registers": ex.get("meter_registers"),
        "late_payment_options": ex.get("late_payment"),
        "fuel_adjustments": ex.get("fpa"),
        "dues_and_credits": ex.get("other_dues"),
        "net_metering_indicators_printed": ex.get("net_metering_indicators"),
        "history": ex.get("history"),
        "other_printed_facts": ex.get("printed_facts"),
        "notices": ex.get("messages"),
        "redacted_or_unreadable": ex.get("redacted_or_unreadable"),
    }


def _answers_schema(ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"answers": {"type": "array", "items": {
            "type": "object",
            # No "enum" here: Gemini's OpenAI-compatible endpoint rejects some schema keywords.
            "properties": {"question_id": {"type": "string", "description": "One of: " + ", ".join(ids)},
                           "answer": {"type": "string"}},
            "required": ["question_id", "answer"]}}},
        "required": ["answers"],
    }


def answer_questions(
    result: BillResult,
    questions: list[tuple[str, str]],
    image: str | Path | bytes | None = None,
    settings: Settings | None = None,
    llm: LLM | None = None,
    use_cache: bool = True,
    _retry: bool = True,
) -> dict[str, str]:
    """questions: [(question_id, question_text)] -> {question_id: answer}."""
    settings = settings or get_settings()
    settings = settings.for_answers()
    llm = llm or LLM(settings)
    ids = [q for q, _ in questions]
    facts, derived = bill_facts(result), compute(result.level1, result.extras)
    q_text = "\n".join(f"{qid}: {q}" for qid, q in questions)
    text = prompts.ANSWER_USER.format(
        facts=json.dumps(facts, ensure_ascii=False, indent=1),
        derived=json.dumps(derived, ensure_ascii=False, indent=1),
        questions=q_text,
    )

    key = hashlib.sha256((text + prompts.ANSWER_SYSTEM + settings.label + str(settings.answer_with_image) + str(settings.calculator_tool)).encode()).hexdigest()[:16]
    cache_file = Path(settings.cache_dir) / "answers" / f"{result.bill_id}_{key}.json"
    if use_cache and cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    parts = None
    if settings.answer_with_image and image is not None:
        parts = prepare_parts(load_image(image), tiles=False)

    final = ToolSpec("submit_answers", "Submit the final answer for every question id.", _answers_schema(ids))
    if settings.calculator_tool:
        system = prompts.ANSWER_SYSTEM
        tools = [ToolSpec("calculate", prompts.CALC_TOOL_DESC,
                          {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
                          calculate_tool), final]
    else:  # one request per bill: rely on the code-computed DERIVED FIGURES
        system = prompts.ANSWER_SYSTEM.replace(prompts.CALC_LINE, prompts.NO_CALC_LINE)
        tools = [final]
    purpose = f"answer:{result.bill_id}:{','.join(ids)}"
    try:
        out = llm.run_tools(system=system, text=text, images=parts, tools=tools,
                            final_tool="submit_answers", purpose=purpose, max_turns=20, max_tokens=8000)
    except LLMError as exc:
        if not parts or "400" not in str(exc):
            raise
        # A provider rejected the request; retry once with text only (the bill data is all in the text).
        out = llm.run_tools(system=system, text=text, images=None, tools=tools,
                            final_tool="submit_answers", purpose=purpose + ":text-only", max_turns=20, max_tokens=8000)
    answers: dict[str, str] = {}
    for item in out.get("answers") or []:
        if isinstance(item, dict) and item.get("question_id") in ids:
            ans = scrub_pii(str(item.get("answer") or "").strip())
            if ans:
                answers[item["question_id"]] = ans
    missing = [q for q in questions if q[0] not in answers]
    if missing and _retry:
        # Ask again only for what's missing (rare).
        answers.update(answer_questions(result, missing, image, settings, llm, use_cache=False, _retry=False))
    for qid in ids:
        answers.setdefault(qid, FALLBACK)
    if all(a != FALLBACK for a in answers.values()):
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8")
    return answers