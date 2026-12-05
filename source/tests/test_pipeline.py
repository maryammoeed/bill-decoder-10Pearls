import csv
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from billdecoder import batch as batch_mod
from billdecoder.calculator import evaluate
from billdecoder.config import get_settings
from billdecoder.derived import compute
from billdecoder.extract import build_extras, extract_bill
from billdecoder.normalize import parse_amount, parse_date, parse_month, to_level1
from billdecoder.validate import run_checks
from tests.fixtures import KESC_0008_RAW

EXPECTED = json.loads((Path(__file__).parent.parent / "eval/expected/KESC_0008.json").read_text())


class FakeLLM:
    """Stands in for the model: returns the fixture reading and canned answers."""
    def __init__(self, raw):
        self.raw, self.calls = raw, []

    def run_tools(self, *, tools, final_tool, text, purpose, **kw):
        self.calls.append(purpose)
        if final_tool == "submit_bill":
            return self.raw
        calc = next(t for t in tools if t.name == "calculate")
        assert "= 16.6" in calc.handler({"expression": "round(569.62/3430.24*100, 1)"})
        ids = [line.split(":")[0] for line in text.split("QUESTIONS:\n")[1].splitlines() if line.strip()]
        return {"answers": [{"question_id": q, "answer": f"Answer to {q}. Ref 07141251234567."} for q in ids]}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY", "test-key")
    return replace(get_settings(), cache_dir=tmp_path / "cache", log_dir=tmp_path / "logs")


def test_parsers():
    assert parse_amount("Rs. 19,964") == 19964
    assert parse_amount("38209CR") == -38209
    assert parse_amount("") is None
    assert parse_amount("39411 / 2") == 39411          # LESCO "arrear / age"
    assert parse_amount("54770CR") == -54770
    assert parse_date("22nd Sep 2026") == "2026-09-22"
    assert parse_month("MAR 2026") == "2026-03"


def test_level1_matches_guide_example():
    assert to_level1(KESC_0008_RAW, "KESC_0008") == EXPECTED


def test_checks_pass_on_consistent_bill():
    assert all(c.ok for c in run_checks(EXPECTED))


def test_derived_figures():
    l1 = to_level1(KESC_0008_RAW, "KESC_0008")
    d = compute(l1, build_extras(KESC_0008_RAW, l1))
    p12 = d["previous_12_months_excluding_current"]
    assert p12["months_with_data"] == 12 and p12["highest"]["units"] == 239
    assert d["same_month_last_year"]["units"] == 141 and d["same_month_last_year"]["difference"] == 10
    assert d["money"]["taxes_share_of_current_bill_percent"] == 16.6
    assert d["seasonal"]["summer_total"] == 197 + 239 + 203
    assert d["payments"]["months_with_billing_or_payment_data"] == 3


def test_calculator():
    assert evaluate("avg([141,138,197])") == pytest.approx(158.6667, 1e-4)
    with pytest.raises(Exception):
        evaluate("__import__('os')")


def test_batch_writes_valid_csvs(tmp_path, settings, monkeypatch):
    bills, tmpl, out = tmp_path / "bills", tmp_path / "csv", tmp_path / "out"
    bills.mkdir(); tmpl.mkdir()
    Image.new("RGB", (900, 1300), "white").save(bills / "KESC_0008.png")
    (tmpl / "level1.csv").write_text("bill_id,json\nKESC_0008,\nLESCO_9999,\n")
    (tmpl / "level2.csv").write_text(
        'bill_id,question_id,question,answer\nKESC_0008,Q1,"Is it, really?",\nKESC_0008,Q2,Second?,\nLESCO_9999,Q1,"Is it, really?",\n')
    fake = FakeLLM(KESC_0008_RAW)
    monkeypatch.setattr(batch_mod, "LLM", lambda s: fake)
    rep = batch_mod.run_batch(bills, tmpl, out, settings)
    rows1 = list(csv.DictReader(open(out / "level1.csv", encoding="utf-8")))
    assert [r["bill_id"] for r in rows1] == ["KESC_0008", "LESCO_9999"]
    assert json.loads(rows1[0]["json"]) == EXPECTED
    assert json.loads(rows1[1]["json"])["provider"] == "LESCO"        # missing image -> nulls, never empty
    rows2 = list(csv.DictReader(open(out / "level2.csv", encoding="utf-8")))
    assert [r["question"] for r in rows2] == ["Is it, really?", "Second?", "Is it, really?"]
    assert all(r["answer"] for r in rows2)
    assert "07141251234567" not in rows2[0]["answer"]                  # PII scrubbed
    assert "LESCO_9999" in rep.errors
    raw_line = (out / "level1.csv").read_text().splitlines()[1]
    assert raw_line.startswith('KESC_0008,"{""provider"":""KE""')     # guide 5.5 format
