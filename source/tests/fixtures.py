"""A raw model reading of training bill KESC_0008, as the model is asked to return it."""

KESC_0008_RAW = {
    "observations": "KE layout, clear scan; names and numbers redacted.",
    "is_electricity_bill": True,
    "provider": "KE", "tariff": "A1-R", "tariff_category": "", "customer_type_or_status": "STAR",
    "sanctioned_load_kw": "3", "bill_month": "2026-04", "reading_date": "2026-04-03",
    "issue_date": "2026-04-07", "due_date": "2026-04-21",
    "meter_registers": [{"label": "Energy", "mf": "", "previous": "8819", "current": "8970", "units": "151"}],
    "previous_reading": "8819", "current_reading": "8970", "units_consumed": "151",
    "charges": [
        {"label": "Fixed Charges", "amount": "900.00", "type": "fixed"},
        {"label": "Variable Upto 100 Units (Protected)", "amount": "1,054.00", "type": "energy"},
        {"label": "Variable Upto 200 Units (Protected)", "amount": "663.51", "type": "energy"},
        {"label": "Uniform Quarterly Adjustment", "amount": "52.91", "type": "quarterly_adjustment"},
        {"label": "FCA :Feb-26", "amount": "125.27", "type": "fpa"},
        {"label": "Additional Surcharge (PHL)", "amount": "64.93", "type": "surcharge"},
    ],
    "total_charges": "2,860.62",
    "taxes": [
        {"label": "Electricity Duty", "amount": "29.41", "type": "electricity_duty"},
        {"label": "Sales Tax u/s 3(1)*", "amount": "520.21", "type": "gst"},
        {"label": "MUCT (KMC)", "amount": "20.00", "type": "municipal_tax"},
    ],
    "total_taxes": "569.62", "current_bill": "3,430.24", "arrears": "-0.53",
    "payable_within_due_date": "3,430",
    "late_payment": [
        {"period": "from 22-Apr to 24-Apr (5% LPS)", "surcharge": "143.03", "payable": "3,574"},
        {"period": "after 24-Apr-26 (10% LPS)", "surcharge": "286.06", "payable": "3,716"},
    ],
    "payable_after_due_date": "3,716",
    "fpa": [{"amount": "125.27", "reference_month": "2026-02", "units": "88", "rate": "1.4235", "source": "Bill Calculation line FCA :Feb-26"}],
    "other_dues": [{"label": "Opening Balance", "amount": "2,576.47"}, {"label": "Payments/Adjustment", "amount": "-2,577.00"}],
    "net_metering_indicators": [],
    "history": [
        {"month": m, "units": u, "billed_amount": "", "payment": "", "pay_date": "", "status": ""}
        for m, u in [("2025-04", "141"), ("2025-05", "138"), ("2025-06", "197"), ("2025-07", "239"),
                     ("2025-08", "203"), ("2025-09", "176"), ("2025-10", "173"), ("2025-11", "187"),
                     ("2025-12", "124"), ("2026-01", "96"), ("2026-02", "88"), ("2026-03", "115"), ("2026-04", "151")]
    ] + [
        {"month": "03/26", "units": "", "billed_amount": "2,577.31", "payment": "2577.00", "pay_date": "16-Mar-26", "status": ""},
        {"month": "02/26", "units": "", "billed_amount": "2,782.51", "payment": "2783.00", "pay_date": "19-Feb-26", "status": ""},
        {"month": "01/26", "units": "", "billed_amount": "2,780.55", "payment": "2780.00", "pay_date": "15-Jan-26", "status": ""},
    ],
    "printed_facts": [{"label": "Energy charges share", "value": "83.39 %"}, {"label": "Taxes share", "value": "16.61 %"}],
    "messages": ["FCA of XWDISCOs is also charged to KE consumers as part of Uniform FCA starting from Jun 25"],
    "redacted_or_unreadable": ["contract no", "consumer no", "meter no"],
}
