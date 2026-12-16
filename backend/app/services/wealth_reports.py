"""PDF and Excel financial-planning report generation (deterministic)."""

from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

REPORT_VERSION = "1.0"
HEADER_FILL = PatternFill("solid", fgColor="123B5A")
HEADER_FONT = Font(bold=True, color="FFFFFF")


def _inr(value) -> str:
    try:
        return f"INR {float(value):,.0f}" if value is not None else "-"
    except (TypeError, ValueError):
        return "-"


def _pct(value) -> str:
    try:
        return f"{float(value):.2f}%" if value is not None else "-"
    except (TypeError, ValueError):
        return "-"


def _num(value, digits=2) -> str:
    try:
        return f"{float(value):,.{digits}f}" if value is not None else "-"
    except (TypeError, ValueError):
        return "-"


def _txt(value) -> str:
    return "-" if value in (None, "") else str(value)


def _write_sheet(workbook: Workbook, title: str, headers: list[str], rows: list[list], widths: list[int] | None = None):
    sheet = workbook.create_sheet(title[:31])
    sheet.append(headers)
    for cell in sheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        sheet.append([("-" if value is None else value) for value in row])
    sheet.freeze_panes = "A2"
    for index, width in enumerate(widths or [22] * len(headers), start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    return sheet


def build_excel_report(health: dict) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    investor = health["investor"]
    nw = health["net_worth"]

    summary_rows = [
        ["Report generated", datetime.now(timezone.utc).isoformat()],
        ["Assessment as of", health["as_of"]],
        ["Age / retirement age", f"{_txt(investor.get('age'))} / {_txt(investor.get('retirement_age'))}"],
        ["Risk classification", investor.get("risk_category")],
        ["Health score", f"{_txt(health.get('health_score'))} ({health.get('health_grade')})"],
        ["Total assets", _inr(nw["total_assets"])],
        ["Total liabilities", _inr(nw["total_liabilities"])],
        ["Net worth", _inr(nw["net_worth"])],
        ["Financial assets", _inr(nw["financial_assets"])],
        ["Non-financial assets", _inr(nw["non_financial_assets"])],
        ["Liquid assets", _inr(nw["liquid_assets"])],
        ["Total investments", _inr(nw["total_investments"])],
        ["Monthly income", _inr(nw["monthly_income"])],
        ["Monthly expenses", _inr(nw["monthly_expenses"])],
        ["Monthly savings", _inr(nw["monthly_savings"])],
        ["Monthly EMI", _inr(nw["monthly_emi"])],
        ["Monthly passive income (estimated)", _inr(nw["monthly_passive_income"])],
    ]
    _write_sheet(workbook, "Summary", ["Item", "Value"], summary_rows, [34, 34])

    asset_rows = [[key, _inr(value)] for key, value in health["asset_breakdown"].items()]
    _write_sheet(workbook, "Assets & Liabilities", ["Asset class", "Value"], asset_rows, [30, 22])
    loan_rows = [
        [loan.get("lender"), loan.get("loan_label"), _inr(loan.get("outstanding_principal")),
         _pct(loan.get("interest_rate")), _inr(loan.get("emi_used")), loan.get("remaining_months"),
         _inr(loan.get("total_interest_payable"))]
        for loan in health["loans"].get("loans", [])
    ]
    _write_sheet(
        workbook, "Loans",
        ["Lender", "Type", "Outstanding", "Rate", "EMI", "Remaining months", "Est. interest"],
        loan_rows, [24, 18, 18, 10, 14, 14, 16],
    )

    allocation_rows = [
        [row["name"], _inr(row["value"]), _pct(row.get("weight_pct"))]
        for row in health["allocation"]["detailed"]
    ]
    _write_sheet(workbook, "Asset Allocation", ["Asset class", "Value", "Weight"], allocation_rows, [30, 20, 12])
    target_rows = [
        [row["group"], _pct(row["current_pct"]), _pct(row["target_pct"]), _pct(row["drift_pct"])]
        for row in health["allocation"]["comparison"]
    ]
    _write_sheet(workbook, "Target Allocation", ["Group", "Current", "Target", "Drift"], target_rows, [18, 12, 12, 12])

    equity_rows = [
        [
            item.get("symbol"), item.get("exchange"), item.get("sector"), item.get("quantity"),
            item.get("avg_price"), item.get("price"), item.get("market_value"),
            item.get("unrealized_pnl"), item.get("weight_pct"),
        ]
        for item in (health["equity"].get("items") or [])
    ]
    _write_sheet(
        workbook, "Equity Portfolio",
        ["Symbol", "Exchange", "Sector", "Quantity", "Avg price", "Price", "Market value", "Unrealised P/L", "Weight %"],
        equity_rows, [14, 10, 22, 10, 12, 12, 16, 16, 10],
    )

    mf_rows = [
        [
            f.get("scheme_name"), f.get("amc"), f.get("category"), f.get("plan_type"), f.get("option_type"),
            _inr(f.get("invested_amount")), _inr(f.get("current_value")), _pct(f.get("absolute_return_pct")),
            _pct(f.get("xirr_pct")), _pct((f.get("returns") or {}).get("3y")), f.get("expense_ratio"),
            f.get("action"), "; ".join(f.get("rationale") or [])[:300],
        ]
        for f in health["mutual_funds"].get("funds", [])
    ]
    _write_sheet(
        workbook, "Mutual Funds",
        ["Scheme", "AMC", "Category", "Plan", "Option", "Invested", "Current value", "Abs return", "XIRR", "3y return", "Expense ratio", "Action", "Rationale"],
        mf_rows, [42, 22, 16, 10, 10, 14, 14, 12, 10, 10, 12, 18, 60],
    )

    other_rows = [
        [
            a.get("asset_type"), a.get("name"), a.get("institution"), _inr(a.get("invested_amount")),
            _inr(a.get("current_value")), json.dumps(a.get("details") or {})[:400],
        ]
        for a in health["assets"].get("assets", [])
    ]
    _write_sheet(workbook, "Other Assets", ["Type", "Name", "Institution", "Invested", "Current value", "Details"], other_rows, [14, 26, 22, 14, 14, 80])

    property_rows = []
    for p in health.get("properties", {}).get("properties", []):
        linked = p.get("linked_loan") or {}
        linked_label = (
            f"{linked.get('loan_label') or linked.get('loan_type') or 'Loan'}"
            f"{' — ' + linked['lender'] if linked.get('lender') else ''} ({_inr(linked.get('outstanding_principal'))})"
            if linked else ""
        )
        property_rows.append([
            p.get("name"), p.get("property_type_label"), p.get("location"), p.get("address"),
            p.get("ownership_type_label"), p.get("ownership_pct"), p.get("purchase_date"),
            _inr(p.get("purchase_price")), _inr(p.get("acquisition_costs")),
            _inr(p.get("current_value")), _inr(p.get("attributable_value")), _inr(p.get("appreciation")),
            p.get("appreciation_pct"), _inr(p.get("monthly_rent")), _inr(p.get("annual_rental_income")),
            _inr(p.get("outstanding_loan")), p.get("loan_source"), linked_label,
            _inr(p.get("attributable_outstanding_loan")), _inr(p.get("net_property_equity")),
            _inr(p.get("attributable_net_equity")), p.get("occupancy_label"), p.get("valuation_date"),
            p.get("valuation_source"), p.get("land_area"), p.get("land_unit"),
            p.get("land_classification"), p.get("irrigation"), p.get("current_usage"), p.get("notes"),
        ])
    _write_sheet(
        workbook, "Properties",
        ["Property", "Type", "Location", "Address", "Ownership", "Ownership %", "Purchase date",
         "Purchase value", "Acquisition costs", "Current value", "Attributable value", "Appreciation",
         "Appreciation %", "Monthly rent", "Annual rent", "Outstanding loan", "Loan source", "Linked loan",
         "My share of loan", "Net property equity", "My net property equity", "Occupancy", "Valuation date",
         "Valuation source", "Land area", "Land unit", "Land classification", "Irrigation",
         "Current usage", "Remarks"],
        property_rows, [24, 20, 20, 28, 12, 12, 14, 16, 16, 16, 18, 16, 14, 14, 14, 16, 12, 34,
                        16, 18, 18, 16, 14, 30, 12, 12, 20, 20, 20, 36],
    )

    pension_rows = [
        [p.get("scheme_label"), p.get("name"), p.get("provider"), _inr(p.get("current_balance")),
         _inr(p.get("monthly_contribution")), _pct(p.get("expected_monthly_pension")), p.get("pension_type"),
         "Yes" if p.get("inflation_adjusted") else "No"]
        for p in health.get("pensions", [])
    ]
    _write_sheet(
        workbook, "Pension Schemes",
        ["Type", "Name", "Provider", "Balance", "Monthly contribution", "Expected monthly pension", "Pension type", "Inflation adjusted"],
        pension_rows, [26, 28, 22, 16, 18, 20, 14, 16],
    )

    retirement_rows = []
    for key, scenario in (health["retirement"].get("scenarios") or {}).items():
        retirement_rows.append([
            scenario.get("label"), _inr(scenario["assumptions"]["inflation_pct"]),
            _pct(scenario["assumptions"]["pre_retirement_return_pct"]),
            _pct(scenario["assumptions"]["post_retirement_return_pct"]),
            _inr(scenario.get("future_monthly_expenses")), _inr(scenario.get("required_corpus")),
            _inr(scenario.get("projected_corpus")), _inr(scenario.get("corpus_gap")),
            _inr(scenario.get("monthly_investment_required")), scenario.get("corpus_depletion_age") or "Not depleted",
        ])
    _write_sheet(
        workbook, "Retirement",
        ["Scenario", "Inflation", "Pre-return", "Post-return", "Future monthly expense", "Required corpus", "Projected corpus", "Gap", "Monthly investment required", "Depletion age"],
        retirement_rows, [14, 10, 12, 12, 20, 18, 18, 16, 22, 16],
    )

    ratio_rows = [
        [r["label"], r["value"], r["unit"], r["reference_range"], r["assessment"], r["explanation"], r["recommended_action"]]
        for r in health.get("ratios", [])
    ]
    _write_sheet(workbook, "Financial Ratios", ["Ratio", "Value", "Unit", "Reference", "Assessment", "Explanation", "Action"], ratio_rows, [28, 12, 22, 30, 18, 60, 50])

    rec_rows = [
        [r["priority"], r["timeframe"], r["action"], r["existing_investment"], r["current_allocation"],
         r["recommended_allocation"], r["reason"], r["tax_impact"], r["exit_charges"]]
        for r in health.get("recommendations", [])
    ]
    _write_sheet(
        workbook, "Recommendations",
        ["Priority", "Timeframe", "Action", "Existing investment", "Current", "Recommended", "Reason", "Tax impact", "Exit charges"],
        rec_rows, [10, 14, 18, 28, 22, 28, 60, 34, 34],
    )

    projections = health.get("projections", {})
    _write_sheet(
        workbook, "Projections",
        ["Metric", "Value"],
        [
            ["Expected return assumption", _pct(projections.get("expected_return_pct"))],
            ["Monthly investment assumed", _inr(projections.get("monthly_investment"))],
            ["Current financial assets", _inr(projections.get("current_financial_assets"))],
            ["5-year projected financial wealth", _inr(projections.get("five_year"))],
            ["10-year projected financial wealth", _inr(projections.get("ten_year"))],
            ["Assumptions", projections.get("assumptions")],
        ],
        [40, 80],
    )

    assumption_rows = [
        ["Report generated", datetime.now(timezone.utc).isoformat()],
        ["Report version", REPORT_VERSION],
        ["Data sources", json.dumps(health.get("data_sources", {}), default=str)],
        ["Methodology / notes", " | ".join(health.get("notes", []))],
        ["Disclaimer", health.get("disclaimer")],
    ]
    _write_sheet(workbook, "Assumptions", ["Item", "Detail"], assumption_rows, [30, 120])

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _table(rows: list[list], widths: list[float] | None = None, header: bool = True) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("LEADING", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#b8c4ce")),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    if header:
        style.extend([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#123B5A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ])
    table.setStyle(TableStyle(style))
    return table


def _p(text) -> str:
    return escape(_txt(text))


def build_pdf_report(health: dict) -> bytes:
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=A4, rightMargin=12 * mm, leftMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
        title="InvestWise AI Financial Planning Report",
    )
    styles = getSampleStyleSheet()
    heading = styles["Heading2"]
    body = styles["BodyText"]
    body.fontSize = 8.5
    body.leading = 11
    story = []
    investor = health["investor"]
    nw = health["net_worth"]

    story.append(Paragraph("InvestWise AI - Financial Planning Report", styles["Title"]))
    story.append(Paragraph(
        f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} | Assessment as of {_p(health.get('as_of'))}",
        body,
    ))
    story.append(Spacer(1, 4 * mm))

    story.append(Paragraph("1. Investor profile", heading))
    story.append(_table([
        ["Age", "Retirement age", "Risk classification", "Health score", "Tolerance", "Capacity"],
        [_txt(investor.get("age")), _txt(investor.get("retirement_age")), _p(investor.get("risk_category")),
         f"{_txt(health.get('health_score'))} ({_p(health.get('health_grade'))})",
         _txt(investor.get("tolerance_score")), _txt(investor.get("capacity_score"))],
    ]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("2. Net worth statement", heading))
    story.append(_table([
        ["Item", "Amount"],
        ["Total assets", _inr(nw["total_assets"])],
        ["Total liabilities", _inr(nw["total_liabilities"])],
        ["Net worth", _inr(nw["net_worth"])],
        ["Financial assets", _inr(nw["financial_assets"])],
        ["Non-financial assets", _inr(nw["non_financial_assets"])],
        ["Liquid assets", _inr(nw["liquid_assets"])],
        ["Total investments", _inr(nw["total_investments"])],
        ["Monthly income / expenses / savings", f"{_inr(nw['monthly_income'])} / {_inr(nw['monthly_expenses'])} / {_inr(nw['monthly_savings'])}"],
        ["Monthly EMI commitments", _inr(nw["monthly_emi"])],
        ["Estimated monthly passive income", _inr(nw["monthly_passive_income"])],
    ], widths=[80 * mm, 100 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("3. Asset allocation", heading))
    story.append(_table([
        ["Asset class", "Value", "Weight", "Target group", "Current %", "Target %", "Drift"],
        *[
            [row["name"], _inr(row["value"]), _pct(row.get("weight_pct")), "", "", "", ""]
            for row in health["allocation"]["detailed"]
        ],
        *[
            ["", "", "", row["group"], _pct(row["current_pct"]), _pct(row["target_pct"]), _pct(row["drift_pct"])]
            for row in health["allocation"]["comparison"]
        ],
    ], widths=[34 * mm, 22 * mm, 16 * mm, 24 * mm, 18 * mm, 18 * mm, 16 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("4. Equity portfolio", heading))
    equity_summary = health["equity"].get("summary") or {}
    story.append(Paragraph(
        f"Holdings: {_txt(equity_summary.get('holdings_count'))} | Invested: {_inr(equity_summary.get('total_invested'))} | "
        f"Market value: {_inr(equity_summary.get('total_market_value'))} | Unrealised P/L: {_inr(equity_summary.get('unrealized_pnl'))}",
        body,
    ))
    equity_rows = [
        ["Symbol", "Sector", "Qty", "Avg price", "Price", "Value", "P/L", "Weight %"]
    ]
    for item in (health["equity"].get("items") or [])[:80]:
        equity_rows.append([
            _p(item.get("symbol")), _p(item.get("sector")), _num(item.get("quantity"), 2),
            _num(item.get("avg_price"), 2), _num(item.get("price"), 2), _inr(item.get("market_value")),
            _inr(item.get("unrealized_pnl")), _pct(item.get("weight_pct")),
        ])
    story.append(_table(equity_rows, widths=[18 * mm, 30 * mm, 14 * mm, 18 * mm, 18 * mm, 24 * mm, 24 * mm, 16 * mm]))
    story.append(PageBreak())

    story.append(Paragraph("5. Mutual fund portfolio", heading))
    mf_rows = [["Scheme", "Category", "Invested", "Current", "Abs %", "XIRR", "3y %", "Action"]]
    for fund in health["mutual_funds"].get("funds", []):
        mf_rows.append([
            _p(fund.get("scheme_name"))[:70], _p(fund.get("category")), _inr(fund.get("invested_amount")),
            _inr(fund.get("current_value")), _pct(fund.get("absolute_return_pct")), _pct(fund.get("xirr_pct")),
            _pct((fund.get("returns") or {}).get("3y")), _p(fund.get("action")),
        ])
    story.append(_table(mf_rows, widths=[55 * mm, 22 * mm, 22 * mm, 22 * mm, 16 * mm, 16 * mm, 14 * mm, 25 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("6. Other assets, deposits and property", heading))
    asset_rows = [["Type", "Name", "Current value", "Invested"]]
    for asset in health["assets"].get("assets", []):
        asset_rows.append([
            _p(asset.get("asset_type")), _p(asset.get("name")), _inr(asset.get("current_value")),
            _inr(asset.get("invested_amount")),
        ])
    story.append(_table(asset_rows, widths=[24 * mm, 70 * mm, 34 * mm, 34 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("6b. Real estate and properties", heading))
    property_rows = [["Property", "Type", "Ownership", "Purchase cost", "Current value", "Attributable", "Appreciation", "Rent / month", "Occupancy"]]
    for p in health.get("properties", {}).get("properties", []):
        property_rows.append([
            _p(p.get("name")), _p(p.get("property_type_label")), f"{_p(p.get('ownership_type_label'))} ({_num(p.get('ownership_pct'), 1)}%)",
            _inr(p.get("total_acquisition_cost")), _inr(p.get("current_value")), _inr(p.get("attributable_value")),
            _inr(p.get("appreciation")), _inr(p.get("monthly_rent")), _p(p.get("occupancy_label")),
        ])
    if len(property_rows) == 1:
        property_rows.append(["-", "No properties recorded", "-", "-", "-", "-", "-", "-", "-"])
    story.append(_table(property_rows, widths=[26 * mm, 22 * mm, 22 * mm, 22 * mm, 22 * mm, 22 * mm, 22 * mm, 18 * mm, 20 * mm]))
    property_totals = health.get("properties", {}).get("totals", {})
    story.append(Paragraph(
        f"Total property value: {_inr(property_totals.get('total_current_value'))}; attributable ownership value: "
        f"{_inr(property_totals.get('attributable_current_value'))}; total outstanding property loans: "
        f"{_inr(property_totals.get('outstanding_loan_informational'))}; attributable loans: "
        f"{_inr(property_totals.get('attributable_outstanding_loan'))}; attributable net property equity: "
        f"{_inr(property_totals.get('attributable_net_equity'))}. Linked Loans records are counted once as liabilities; "
        "manual property loans are a fallback. Property appreciation is not guaranteed.",
        body,
    ))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("7. Pension schemes", heading))
    pension_rows = [["Type", "Name", "Balance", "Monthly contribution", "Expected monthly pension", "Basis"]]
    for p in health.get("pensions", []):
        pension_rows.append([
            _p(p.get("scheme_label")), _p(p.get("name")), _inr(p.get("current_balance")),
            _inr(p.get("monthly_contribution")), _inr(p.get("expected_monthly_pension")),
            _p(p.get("pension_type")),
        ])
    if len(pension_rows) == 1:
        pension_rows.append(["-", "No pension schemes recorded", "-", "-", "-", "-"])
    story.append(_table(pension_rows, widths=[28 * mm, 46 * mm, 22 * mm, 24 * mm, 28 * mm, 18 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("8. Loans and liabilities", heading))
    loan_rows = [["Lender", "Type", "Outstanding", "Rate", "EMI", "Months left", "Est. interest"]]
    for loan in health["loans"].get("loans", []):
        loan_rows.append([
            _p(loan.get("lender")), _p(loan.get("loan_label")), _inr(loan.get("outstanding_principal")),
            _pct(loan.get("interest_rate")), _inr(loan.get("emi_used")), _txt(loan.get("remaining_months")),
            _inr(loan.get("total_interest_payable")),
        ])
    if len(loan_rows) == 1:
        loan_rows.append(["-", "No loans recorded", "-", "-", "-", "-", "-"])
    story.append(_table(loan_rows, widths=[32 * mm, 26 * mm, 26 * mm, 16 * mm, 22 * mm, 20 * mm, 28 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("9. Retirement corpus projection", heading))
    retirement_rows = [["Scenario", "Inflation", "Pre / post return", "Future monthly expense", "Required corpus", "Projected corpus", "Gap", "Monthly investment", "Depletion age"]]
    for scenario in (health["retirement"].get("scenarios") or {}).values():
        retirement_rows.append([
            _p(scenario.get("label")), _pct(scenario["assumptions"]["inflation_pct"]),
            f"{_pct(scenario['assumptions']['pre_retirement_return_pct'])} / {_pct(scenario['assumptions']['post_retirement_return_pct'])}",
            _inr(scenario.get("future_monthly_expenses")), _inr(scenario.get("required_corpus")),
            _inr(scenario.get("projected_corpus")), _inr(scenario.get("corpus_gap")),
            _inr(scenario.get("monthly_investment_required")),
            _txt(scenario.get("corpus_depletion_age") or "Not depleted"),
        ])
    if len(retirement_rows) == 1:
        retirement_rows.append(["-", "Complete the retirement profile", "-", "-", "-", "-", "-", "-", "-"])
    story.append(_table(retirement_rows, widths=[20 * mm, 14 * mm, 24 * mm, 24 * mm, 24 * mm, 24 * mm, 20 * mm, 24 * mm, 22 * mm]))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        "Guaranteed pension income is shown separately from variable/estimated pension income. Projected corpus uses estimated returns and is not guaranteed.",
        body,
    ))
    story.append(PageBreak())

    story.append(Paragraph("10. Financial health ratios", heading))
    ratio_rows = [["Ratio", "Value", "Reference", "Assessment", "Corrective action"]]
    for ratio in health.get("ratios", []):
        ratio_rows.append([
            _p(ratio["label"]), f"{_txt(ratio['value'])} {_p(ratio['unit'])}", _p(ratio["reference_range"]),
            _p(ratio["assessment"]), _p(ratio["recommended_action"]),
        ])
    story.append(_table(ratio_rows, widths=[36 * mm, 24 * mm, 32 * mm, 22 * mm, 64 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("11. Recommended actions", heading))
    rec_rows = [["Priority", "Timeframe", "Action", "Existing", "Current", "Recommended", "Reason"]]
    for rec in health.get("recommendations", []):
        rec_rows.append([
            _p(rec["priority"]), _p(rec["timeframe"]), _p(rec["action"]), _p(rec["existing_investment"]),
            _p(rec["current_allocation"]), _p(rec["recommended_allocation"]), _p(rec["reason"])[:260],
        ])
    story.append(_table(rec_rows, widths=[14 * mm, 18 * mm, 22 * mm, 28 * mm, 22 * mm, 28 * mm, 54 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("12. 5-year and 10-year projections", heading))
    projections = health.get("projections", {})
    story.append(_table([
        ["Metric", "Value"],
        ["Expected return assumption", _pct(projections.get("expected_return_pct"))],
        ["Monthly investment assumed", _inr(projections.get("monthly_investment"))],
        ["Current financial assets", _inr(projections.get("current_financial_assets"))],
        ["5-year projected financial wealth", _inr(projections.get("five_year"))],
        ["10-year projected financial wealth", _inr(projections.get("ten_year"))],
        ["Assumptions", _p(projections.get("assumptions"))],
    ], widths=[70 * mm, 110 * mm]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("13. Assumptions, sources and limitations", heading))
    for note in health.get("notes", []):
        story.append(Paragraph(f"- {_p(note)}", body))
    story.append(Paragraph(f"Reference rates: {_p(json.dumps(health.get('data_sources', {}).get('reference_rates', {})))}", body))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(_p(health.get("disclaimer")), body))

    document.build(story)
    return output.getvalue()
