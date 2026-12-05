"""Visual layer for the Streamlit app: theme CSS and small HTML building blocks.

Design idea: the decoded bill reads like a plain-language statement. The one
memorable element is the meter readout, styled like the LCD on the meters
photographed on Pakistani bills. The amount due gets the yellow highlight
that LESCO/IESCO print behind "payable within due date". Everything else
stays quiet: one typeface, cool paper, slate ink, utility green for actions.
"""
from __future__ import annotations

from datetime import date
from html import escape

PAPER = "#EEF1EE"
SURFACE = "#FFFFFF"
INK = "#17202A"
SLATE = "#5C6773"
RULE = "#D6DCD8"
GREEN = "#1D5A43"
GREEN_SOFT = "#A9BDB1"
LCD = "#C5D3B2"
LCD_INK = "#1E2A19"
MARKER = "#F5D04A"
TAX = "#7A8B99"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400;500;600;700;800&family=Share+Tech+Mono&display=swap');

.stApp {{ background: {PAPER}; }}
.stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea, .stApp button,
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp td, .stApp th {{
  font-family: 'Schibsted Grotesk', system-ui, sans-serif;
}}
.block-container {{ padding-top: 3.4rem; max-width: 1240px; }}
[data-testid="stSidebar"] {{ background: {SURFACE}; border-right: 1px solid {RULE}; }}
.stApp h1, .stApp h2, .stApp h3 {{ color: {INK}; letter-spacing: -0.01em; }}

/* header */
.bd-head {{ display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap; margin-bottom: .4rem; }}
.bd-head h1 {{ font-size: 2.1rem; font-weight: 800; margin: 0; padding: 0; color: {INK}; letter-spacing: -0.025em; }}
.bd-head p {{ margin: 0; color: {SLATE}; font-size: 1rem; }}

/* empty state */
.bd-empty {{ background: {SURFACE}; border: 1px dashed {GREEN_SOFT}; border-radius: 14px; padding: 28px 30px; max-width: 62ch; }}
.bd-empty h3 {{ margin: 0 0 6px; font-size: 1.25rem; }}
.bd-empty p {{ margin: 0; color: {SLATE}; line-height: 1.55; }}

/* bill image */
[data-testid="stImage"] img {{ border-radius: 10px; border: 1px solid {RULE}; box-shadow: 0 1px 0 {RULE}; background: {SURFACE}; }}

/* keep the bill image in view while scrolling the details */
[data-testid="stColumn"]:has(.st-key-billimg) {{ position: sticky; top: 4.2rem; align-self: flex-start; }}

/* statement */
.bd-statement {{ margin: 0 0 18px; }}
.bd-kicker {{ color: {SLATE}; font-size: .98rem; margin: 0 0 4px; }}
.bd-due {{ font-size: 2.35rem; line-height: 1.15; font-weight: 800; color: {INK}; margin: 0; letter-spacing: -0.025em; }}
.bd-due mark {{ background: linear-gradient(transparent 55%, {MARKER} 55%); color: inherit; padding: 0 .08em; }}
.bd-sub {{ color: {INK}; font-size: 1.02rem; margin: 8px 0 0; }}
.bd-facts {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }}
.bd-facts span {{ border: 1px solid {RULE}; background: {SURFACE}; color: {SLATE}; border-radius: 999px; padding: 3px 11px; font-size: .84rem; }}
.bd-facts span.on {{ border-color: {GREEN}; color: {GREEN}; font-weight: 600; }}

/* meter readout, the signature element */
.bd-meter {{ background: #2B3A33; border-radius: 16px; padding: 14px; margin: 6px 0 22px; }}
.bd-lcd {{ background: {LCD}; border-radius: 8px; padding: 14px 18px; display: grid;
  grid-template-columns: 1fr auto 1fr 1.15fr; align-items: end; gap: 10px;
  box-shadow: inset 0 2px 6px rgba(30,42,25,.28); }}
.bd-lcd div small {{ display: block; color: #4A5A42; font-size: .78rem; margin-bottom: 2px; }}
.bd-lcd b {{ font-family: 'Share Tech Mono', monospace; font-weight: 400; color: {LCD_INK}; font-size: 1.9rem; line-height: 1; }}
.bd-lcd .op {{ font-family: 'Share Tech Mono', monospace; color: #4A5A42; font-size: 1.5rem; padding-bottom: 2px; }}
.bd-lcd .used {{ border-left: 2px solid rgba(30,42,25,.25); padding-left: 14px; }}
.bd-lcd .used b {{ font-size: 2.6rem; }}
.bd-lcd .used em {{ font-style: normal; font-family: 'Share Tech Mono', monospace; color: #4A5A42; margin-left: 4px; }}
.bd-meter p {{ color: #C9D3CC; font-size: .85rem; margin: 10px 4px 0; }}
@media (max-width: 640px) {{
  .bd-lcd {{ grid-template-columns: 1fr 1fr; }}
  .bd-lcd .op {{ display: none; }}
  .bd-lcd .used {{ grid-column: span 2; border-left: 0; padding-left: 0; }}
  .bd-due {{ font-size: 1.8rem; }}
}}

/* money split */
.bd-section {{ font-size: 1.08rem; font-weight: 700; color: {INK}; margin: 4px 0 8px; }}
.bd-split {{ display: flex; height: 14px; border-radius: 999px; overflow: hidden; background: {RULE}; }}
.bd-split i {{ display: block; }}
.bd-legend {{ display: flex; gap: 18px; flex-wrap: wrap; margin: 8px 0 14px; color: {SLATE}; font-size: .9rem; }}
.bd-legend b {{ color: {INK}; font-weight: 600; }}
.bd-dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }}

/* line items */
.stMarkdown table.bd-lines {{ width: 100%; display: table; border-collapse: collapse; font-size: .95rem; margin: 0 0 14px; border: 0; }}
.stMarkdown table.bd-lines tr, .stMarkdown table.bd-lines tr:nth-child(even) {{ background: transparent; }}
.stMarkdown table.bd-lines td {{ padding: 8px 2px; border: 0; border-bottom: 1px solid {RULE}; vertical-align: baseline; }}
.stMarkdown table.bd-lines td.amt {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; color: {INK}; font-weight: 600; }}
.stMarkdown table.bd-lines td small {{ display: inline; margin-left: 8px; }}
.stMarkdown table.bd-lines tr.total td {{ border-bottom: 0; border-top: 2px solid {INK}; font-weight: 700; }}
.stMarkdown table.bd-lines td.neg {{ color: {GREEN}; }}
.bd-note {{ color: {SLATE}; font-size: .88rem; }}
.stMarkdown table.bd-lines td small {{ color: {SLATE}; font-size: .8rem; }}
.bd-ask {{ margin-top: 30px !important; font-size: 1.35rem !important; border-top: 1px solid {RULE}; padding-top: 22px; }}
[data-testid="stChatMessageAvatarCustom"], [data-testid="stChatMessage"] [data-testid="stIconMaterial"] {{ color: {GREEN}; }}

/* buttons */
.stButton > button[kind="primary"] {{ background: {GREEN}; border-color: {GREEN}; border-radius: 10px; font-weight: 600; padding: .55rem 1.2rem; }}
.stButton > button[kind="primary"]:hover {{ background: #164836; border-color: #164836; }}
.stButton > button[kind="secondary"] {{ border-radius: 999px; border-color: {RULE}; background: {SURFACE}; color: {INK}; font-size: .86rem; }}
.stButton > button[kind="secondary"]:hover {{ border-color: {GREEN}; color: {GREEN}; }}
[data-testid="stExpander"] details {{ border-color: {RULE}; border-radius: 10px; background: {SURFACE}; }}
[data-testid="stChatMessage"] {{ background: {SURFACE}; border: 1px solid {RULE}; border-radius: 12px; }}
.stTabs [data-baseweb="tab"] {{ font-weight: 600; }}
.stTabs [aria-selected="true"] {{ color: {GREEN}; }}
</style>
"""


# --------------------------------------------------------------------------- formatting
def money(x, decimals: bool = True) -> str:
    if x is None:
        return "not shown"
    s = f"{abs(x):,.2f}".rstrip("0").rstrip(".") if decimals else f"{abs(x):,.0f}"
    return f"PKR {'-' if x < 0 else ''}{s}"


def nice_date(iso: str | None) -> str:
    if not iso:
        return "a date not shown on the bill"
    try:
        d = date.fromisoformat(iso)
        return f"{d.day} {d.strftime('%B %Y')}"
    except ValueError:
        return iso


def num(x) -> str:
    return "—" if x is None else f"{x:,}"


# --------------------------------------------------------------------------- blocks
def header() -> str:
    return ('<div class="bd-head"><h1>⚡ Utility Bill Decoder</h1>'
            '<p>Your K-Electric, LESCO or IESCO bill, in plain language.</p></div>')


def empty_state() -> str:
    return ('<div class="bd-empty"><h3>Start with a photo of your bill</h3>'
            '<p>Upload a scan, screenshot or photo of an electricity bill, or pick one of the sample bills. '
            "You'll see what you owe and by when, what you used, where the money goes, and you can ask "
            'questions about it.</p></div>')


def statement(l1: dict, ex: dict, month: str) -> str:
    within, after, due = l1.get("payable_within_due_date"), l1.get("payable_after_due_date"), l1.get("due_date")
    provider = escape(l1.get("provider") or "Electricity")
    if within is None:
        head = "The amount to pay isn't readable on this bill"
    elif within < 0:
        head = f"Nothing to pay: you're <mark>{money(-within)}</mark> in credit"
    elif within == 0:
        head = "<mark>Nothing to pay</mark> this month"
    else:
        head = f"Pay <mark>{money(within)}</mark> by {nice_date(due)}"
    sub = ""
    if within and within > 0 and after is not None and after > within:
        sub = f'<p class="bd-sub">After the due date it becomes {money(after)}, which is {money(after - within)} more.</p>'
    facts = []
    if l1.get("tariff"):
        facts.append(f"Tariff {escape(str(l1['tariff']))}")
    if l1.get("sanctioned_load_kw") is not None:
        facts.append(f"{l1['sanctioned_load_kw']:g} kW sanctioned load")
    for k in ("tariff_category", "customer_type_or_status"):
        if ex.get(k):
            facts.append(escape(str(ex[k])))
    chips = "".join(f"<span>{f}</span>" for f in facts)
    if ex.get("net_metering_indicators"):
        chips += '<span class="on">Net metering (solar)</span>'
    return (f'<div class="bd-statement"><p class="bd-kicker">{provider} bill for {escape(month)}</p>'
            f'<h2 class="bd-due">{head}</h2>{sub}<div class="bd-facts">{chips}</div></div>')


def meter(l1: dict) -> str:
    prev, cur, units = l1.get("previous_reading"), l1.get("current_reading"), l1.get("units_consumed")
    if prev is not None and cur is not None:
        readings = (f'<div><small>Previous reading</small><b>{num(prev)}</b></div><span class="op">→</span>'
                    f'<div><small>Current reading</small><b>{num(cur)}</b></div>')
    else:
        readings = ('<div style="grid-column: span 3"><small>Meter readings</small>'
                    '<b style="font-size:1.1rem">several registers, see details</b></div>')
    used = (f'<div class="used"><small>Used this month</small><b>{num(units)}</b><em>units</em></div>'
            if units is not None else '<div class="used"><small>Used this month</small><b>—</b></div>')
    parts = []
    if l1.get("reading_date"):
        parts.append(f"Meter read on {nice_date(l1['reading_date'])}")
    if l1.get("issue_date"):
        parts.append(f"bill issued {nice_date(l1['issue_date'])}")
    cap = f"<p>{', '.join(parts)}.</p>" if parts else ""
    return f'<div class="bd-meter"><div class="bd-lcd">{readings}{used}</div>{cap}</div>'


def split(l1: dict) -> str:
    c, t, cb = l1.get("total_charges"), l1.get("total_taxes"), l1.get("current_bill")
    if c is None or t is None or c + t <= 0 or c < 0 or t < 0:
        return ""
    pc = 100 * c / (c + t)
    bar = (f'<div class="bd-split" role="img" aria-label="Charges {pc:.0f} percent, taxes {100 - pc:.0f} percent">'
           f'<i style="width:{pc:.2f}%;background:{GREEN}"></i><i style="width:{100 - pc:.2f}%;background:{TAX}"></i></div>')
    legend = (f'<div class="bd-legend"><span><span class="bd-dot" style="background:{GREEN}"></span>'
              f'Electricity charges <b>{money(c)}</b> ({pc:.1f}%)</span>'
              f'<span><span class="bd-dot" style="background:{TAX}"></span>Taxes and duties <b>{money(t)}</b> ({100 - pc:.1f}%)</span>'
              + (f'<span>This month\'s bill <b>{money(cb)}</b></span>' if cb is not None else "") + "</div>")
    return f'<p class="bd-section">Where the money goes</p>{bar}{legend}'


def lines(items: list[dict], labels: dict, names: dict, total, total_label: str, empty: str) -> str:
    if not items:
        note = f"{empty} Total: <b>{money(total)}</b>." if total is not None else empty
        return f'<p class="bd-note">{note}</p>'
    rows = []
    for it in items:
        label = labels.get((it["type"], it["amount"])) or names[it["type"]]
        kind = names[it["type"]]
        sub = f"<small>{escape(kind)}</small>" if kind.lower() != str(label).lower() else ""
        cls = "amt neg" if it["amount"] < 0 else "amt"
        rows.append(f'<tr><td>{escape(str(label))}{sub}</td><td class="{cls}">{money(it["amount"])}</td></tr>')
    if total is not None:
        rows.append(f'<tr class="total"><td>{total_label}</td><td class="amt">{money(total)}</td></tr>')
    return f'<table class="bd-lines">{"".join(rows)}</table>'