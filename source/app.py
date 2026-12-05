"""Utility Bill Decoder: Streamlit app.

Run:  streamlit run app.py
"""
from __future__ import annotations

import hashlib
import io
import os
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from billdecoder.answer import answer_questions
from billdecoder.batch import run_batch
from billdecoder.config import SOURCE_DIR, ConfigError, get_settings, resolve_path
from billdecoder.derived import compute
from billdecoder.extract import NotABillError, extract_bill
from billdecoder.imaging import SUPPORTED, ImageError
from billdecoder.llm import LLMError
from billdecoder.normalize import month_label
import ui

DATA_DIR = resolve_path(os.getenv("DATA_DIR") or "../data")
OUTPUT_DIR = SOURCE_DIR.parent / "output"

CHARGE_NAMES = {"energy": "Energy (units used)", "fixed": "Fixed charges", "fpa": "Fuel price adjustment (FPA/FCA)",
                "quarterly_adjustment": "Quarterly tariff adjustment", "surcharge": "Surcharge",
                "meter_rent": "Meter rent", "subsidy": "Government subsidy", "other": "Other charge"}
TAX_NAMES = {"gst": "Sales tax (GST)", "electricity_duty": "Electricity duty", "income_tax": "Income tax",
             "municipal_tax": "Municipal / local tax", "other_tax": "Other tax or fee"}
EXAMPLES = [
    "How much of my bill is taxes?",
    "What happens if I pay late?",
    "Which month in the last 12 months had the highest units?",
    "Is this a net-metered (solar) connection?",
    "How many units should I expect next month?",
]

st.set_page_config(page_title="Utility Bill Decoder", page_icon="⚡", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)


# --------------------------------------------------------------------------- helpers
def pkr(x) -> str:
    if x is None:
        return "-"
    neg = x < 0
    s = f"{abs(x):,.2f}".rstrip("0").rstrip(".")
    return f"PKR {'-' if neg else ''}{s}" + (" (credit)" if neg else "")


def num(x) -> str:
    return "-" if x is None else f"{x:,}"


def load_settings():
    try:
        return get_settings(), None
    except ConfigError as exc:
        return None, str(exc)


def sample_bills() -> dict[str, Path]:
    found = {}
    for split in ("train", "test"):
        folder = DATA_DIR / split / "bills"
        if folder.exists():
            for p in sorted(folder.iterdir()):
                if p.suffix.lower() in SUPPORTED:
                    found[f"{p.stem}  ({split})"] = p
    return found


def run_safely(fn, *args, **kwargs):
    """Run a pipeline step and show a clear error instead of a traceback."""
    try:
        return fn(*args, **kwargs)
    except ConfigError as exc:
        st.error(f"Configuration problem: {exc}")
    except ImageError as exc:
        st.error(f"Image problem: {exc}")
    except NotABillError as exc:
        st.warning(str(exc))
    except LLMError as exc:
        st.error(f"Model error: {exc}")
    except FileNotFoundError as exc:
        st.error(str(exc))
    except Exception as exc:  # last resort, still readable
        st.error(f"Something went wrong: {type(exc).__name__}: {exc}")
    return None


# --------------------------------------------------------------------------- sidebar
settings, config_error = load_settings()
with st.sidebar:
    st.subheader("Settings")
    if config_error:
        st.error(config_error)
    else:
        st.success(f"Model: **{settings.label}**")
    use_cache = st.toggle("Reuse cached results", value=True,
                          help="Skip the model call when the same bill was already processed with the same model.")
    if settings:
        verify = st.toggle("Re-read bill when totals don't add up", value=settings.verify_pass)
        settings = replace(settings, verify_pass=verify)
    st.divider()
    st.markdown("<span class='small-note'>Amounts are shown exactly as printed. Checks flag totals that "
                "don't add up; they never change a value.</span>", unsafe_allow_html=True)

st.markdown(ui.header(), unsafe_allow_html=True)
tab_decode, tab_batch = st.tabs(["Decode a bill", "Generate CSV results"])

# --------------------------------------------------------------------------- decode tab
with tab_decode:
    src_col, pick_col = st.columns([1, 1])
    with src_col:
        nonce = st.session_state.setdefault("input_nonce", 0)
        upload = st.file_uploader("Upload a bill image", type=["png", "jpg", "jpeg", "webp"], key=f"upload_{nonce}")
    with pick_col:
        samples = sample_bills()
        choice = st.selectbox("…or pick a sample bill", ["-"] + list(samples), disabled=not samples, key=f"sample_{nonce}")

    image_bytes, bill_id = None, None
    if upload is not None:
        image_bytes, bill_id = upload.getvalue(), Path(upload.name).stem
    elif choice != "-":
        image_bytes, bill_id = samples[choice].read_bytes(), samples[choice].stem

    if image_bytes is None:
        st.markdown(ui.empty_state(), unsafe_allow_html=True)
    else:
        key = hashlib.sha256(image_bytes).hexdigest()[:16]
        if st.session_state.get("bill_key") != key:
            st.session_state.update(bill_key=key, result=None, chat=[])

        def _start_over():
            # New widget keys empty the uploader and the sample picker; the cache keeps earlier results.
            st.session_state.input_nonce = st.session_state.get("input_nonce", 0) + 1
            st.session_state.update(bill_key=None, result=None, chat=[])

        st.button("Decode another bill", icon=":material/restart_alt:", on_click=_start_over)

        left, right = st.columns([5, 7], gap="large")
        with left:
            with st.container(key="billimg"):
                st.image(image_bytes, caption=f"{bill_id} (as uploaded)", width="stretch")
        with right:
            if st.session_state.result is None:
                st.markdown(f'<p class="bd-kicker">Ready to read <b>{bill_id}</b>.</p>', unsafe_allow_html=True)
                if st.button("Read this bill", type="primary", disabled=settings is None):
                    with st.status("Reading the bill…", expanded=True) as status:
                        res = run_safely(extract_bill, image_bytes, bill_id, settings, use_cache=use_cache,
                                         progress=status.write)
                        status.update(label="Done" if res else "Failed", state="complete" if res else "error")
                    if res:
                        st.session_state.result = res
                        st.rerun()
                if settings is None:
                    st.caption("Set API_KEY in source/.env and restart the app to enable extraction.")

            res = st.session_state.result
            if res:
                l1, ex = res.level1, res.extras
                st.markdown(ui.statement(l1, ex, month_label(l1["bill_month"])), unsafe_allow_html=True)
                st.markdown(ui.meter(l1), unsafe_allow_html=True)
                if ex.get("meter_registers") and len(ex["meter_registers"]) > 1:
                    with st.expander("Meter registers"):
                        st.dataframe(pd.DataFrame(ex["meter_registers"]), hide_index=True, width="stretch")
                st.markdown(ui.split(l1), unsafe_allow_html=True)

                st.markdown('<p class="bd-section">Charges</p>', unsafe_allow_html=True)
                labels = {(c["type"], c["amount"]): c["label"] for c in ex.get("charge_lines", [])}
                st.markdown(ui.lines(l1["charges"], labels, CHARGE_NAMES, l1["total_charges"], "Total charges",
                                     "No itemised charges on this bill."), unsafe_allow_html=True)
                st.markdown('<p class="bd-section">Taxes and duties</p>', unsafe_allow_html=True)
                labels = {(t["type"], t["amount"]): t["label"] for t in ex.get("tax_lines", [])}
                st.markdown(ui.lines(l1["taxes"], labels, TAX_NAMES, l1["total_taxes"], "Total taxes",
                                     "This bill prints only a combined tax amount."), unsafe_allow_html=True)
                arrears = l1.get("arrears")
                if arrears:
                    word = "credit carried forward" if arrears < 0 else "unpaid amount carried forward"
                    st.markdown(f'<p class="bd-note">Includes {ui.money(abs(arrears))} {word} from earlier bills.</p>',
                                unsafe_allow_html=True)

                hist = [h for h in ex.get("history", []) if h.get("units") is not None]
                if hist:
                    st.markdown('<p class="bd-section">Units used, month by month</p>', unsafe_allow_html=True)
                    df = pd.DataFrame([{"Month": h["month"], "Units": h["units"],
                                        "Current": h["month"] == l1["bill_month"]} for h in hist])
                    df["Label"] = pd.to_datetime(df["Month"] + "-01").dt.strftime("%b %y")
                    chart = alt.Chart(df).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                        x=alt.X("Label:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
                        y=alt.Y("Units:Q", title="Units"),
                        color=alt.condition("datum.Current", alt.value(ui.GREEN), alt.value(ui.GREEN_SOFT)),
                        tooltip=[alt.Tooltip("Label:N", title="Month"), "Units"],
                    ).properties(height=220).configure_view(strokeWidth=0).configure_axis(
                        grid=False, domainColor=ui.RULE, tickColor=ui.RULE, labelColor=ui.SLATE, titleColor=ui.SLATE,
                        labelFont="Schibsted Grotesk", titleFont="Schibsted Grotesk").configure(background="transparent")
                    st.altair_chart(chart, width="stretch")
                pay = [h for h in ex.get("history", []) if h.get("billed_amount") is not None or h.get("payment") is not None]
                if pay:
                    with st.expander("Bills and payments"):
                        st.dataframe(pd.DataFrame([{"Month": h["month"], "Billed (PKR)": h["billed_amount"],
                                                    "Paid (PKR)": h["payment"], "Pay date": h["pay_date"]} for h in pay]),
                                     hide_index=True, width="stretch")

                bad = [c for c in res.checks if not c["ok"]]
                with st.expander(f"Accuracy checks: {len(res.checks) - len(bad)} of {len(res.checks)} add up"
                                 + (f", bill read {res.passes} times" if res.passes > 1 else "")):
                    for c in res.checks:
                        st.markdown(f"{'✅' if c['ok'] else '⚠️'} **{c['name']}**: {c['detail']}")
                    if ex.get("observations"):
                        st.caption(f"Model notes: {ex['observations']}")
                with st.expander("Extracted data (Level 1 JSON)"):
                    st.json(l1)

                with st.expander("Figures computed from this bill (used for answers)"):
                    st.json(compute(l1, ex))

        # -------------------------------------------------------------- Q&A (full width)
        res = st.session_state.result
        if res:
            st.markdown('<p class="bd-section bd-ask">Ask about this bill</p>', unsafe_allow_html=True)
            clicked = None
            with st.container(horizontal=True):
                for q in EXAMPLES:
                    if st.button(q):
                        clicked = q
            avatars = {"user": ":material/person:", "assistant": ":material/bolt:"}
            for turn in st.session_state.chat:
                with st.chat_message(turn["role"], avatar=avatars[turn["role"]]):
                    st.write(turn["text"])
            pending = st.session_state.pop("pending_q", None)
            if pending:
                with st.chat_message("assistant", avatar=avatars["assistant"]):
                    with st.spinner("Reading your bill for the answer…"):
                        ans = run_safely(answer_questions, res, [("Q", pending)], image_bytes, settings,
                                         use_cache=use_cache)
                if ans:
                    st.session_state.chat.append({"role": "assistant", "text": ans["Q"]})
                    st.rerun()
            question = st.chat_input("Ask anything about this bill, e.g. why is it higher than last month?") or clicked
            if question:
                st.session_state.chat.append({"role": "user", "text": question})
                st.session_state.pending_q = question
                st.rerun()

# --------------------------------------------------------------------------- batch tab
def _zip_results(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


with tab_batch:
    st.markdown('<p class="bd-section">Create level1.csv and level2.csv for a set of bills</p>'
                '<p class="bd-note">This runs the same code as <code>cli.py run</code>. When it finishes, '
                "download the results. Your browser saves them to your Downloads folder.</p>",
                unsafe_allow_html=True)
    server_data = (DATA_DIR / "test" / "bills").exists()
    sources = ["Upload bills and templates", "Use the test bills on this computer"] if server_data else ["Upload bills and templates"]
    source = st.radio("Bills to process", sources, horizontal=True, label_visibility="collapsed")

    ready, run_args = False, None
    if source.startswith("Upload"):
        u1, u2 = st.columns([3, 2], gap="medium")
        bill_files = u1.file_uploader("Bill images", type=["png", "jpg", "jpeg", "webp"], accept_multiple_files=True,
                                      help="Each file name (without extension) is the bill_id used in the templates.")
        tmpl_files = u2.file_uploader("Templates: level1.csv and level2.csv", type=["csv"], accept_multiple_files=True)
        names = {f.name.lower() for f in tmpl_files or []}
        missing = [n for n in ("level1.csv", "level2.csv") if n not in names]
        if bill_files and tmpl_files and missing:
            st.warning(f"Also upload {' and '.join(missing)} (keep these exact file names).")
        ready = bool(bill_files) and not missing
        run_args = ("upload", bill_files, tmpl_files)
    else:
        st.caption(f"Bills: {DATA_DIR / 'test' / 'bills'}. Templates: {DATA_DIR / 'test' / 'csv'}. "
                   f"A copy is also saved to {OUTPUT_DIR}.")
        ready = True
        run_args = ("local",)

    if st.button("Generate results", type="primary", disabled=settings is None or not ready):
        with st.status("Running on all bills…", expanded=True) as status:
            with tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                if run_args[0] == "upload":
                    bills_dir, tmpl_dir, out_dir = tmp / "bills", tmp / "csv", tmp / "out"
                    bills_dir.mkdir(); tmpl_dir.mkdir()
                    for f in run_args[1]:
                        (bills_dir / Path(f.name).name).write_bytes(f.getvalue())
                    for f in run_args[2]:
                        (tmpl_dir / Path(f.name).name.lower()).write_bytes(f.getvalue())
                else:
                    bills_dir, tmpl_dir, out_dir = DATA_DIR / "test" / "bills", DATA_DIR / "test" / "csv", OUTPUT_DIR
                rep = run_safely(run_batch, bills_dir, tmpl_dir, out_dir, settings, progress=status.write,
                                 use_cache=use_cache)
                files = {}
                if rep:
                    for path in (rep.level1_path, rep.level2_path):
                        if Path(path).exists():
                            files[Path(path).name] = Path(path).read_bytes()
            status.update(label="Finished" if rep else "Failed", state="complete" if rep else "error")
        if rep:
            st.session_state.report = {"errors": rep.errors, "failed_checks": rep.failed_checks,
                                       "bills": rep.bills, "questions": rep.questions, "files": files}

    rep = st.session_state.get("report")
    if rep:
        if rep["errors"]:
            st.warning(f"{len(rep['errors'])} of {rep['bills']} bills could not be processed. Their rows are filled "
                       "with empty values and a short explanation.")
            with st.expander("Which bills, and why"):
                for k, v in rep["errors"].items():
                    st.markdown(f"**{k}**: {v}")
        else:
            st.success(f"Done: {rep['bills']} bills and {rep['questions']} answers. Download the results below.")
        if rep["failed_checks"]:
            st.caption("Totals that don't add up on the printed bill (values kept as printed): "
                       + "; ".join(f"{k}: {', '.join(v)}" for k, v in rep["failed_checks"].items()))
        files = rep["files"]
        if files:
            with st.container(horizontal=True):
                st.download_button("Download results (.zip)", _zip_results(files), "bill-decoder-results.zip",
                                   "application/zip", type="primary", on_click="ignore", icon=":material/download:")
                for name, data in files.items():
                    st.download_button(f"Download {name}", data, name, "text/csv", on_click="ignore")
            for name, data in files.items():
                with st.expander(f"Preview {name}"):
                    st.dataframe(pd.read_csv(io.BytesIO(data)), hide_index=True, width="stretch", height=260)