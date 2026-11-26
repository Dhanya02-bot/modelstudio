# -*- coding: utf-8 -*-
"""Generic institutional PDF report builder — works for any company model."""
import io
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer,
                                Table, TableStyle, Image, PageBreak, HRFlowable)
import os
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import charts_generic

# Portable font loading: bundled ./fonts first, then common system paths
_HERE = os.path.dirname(os.path.abspath(__file__))
_FONT_CANDIDATES = {
    "DVS": [os.path.join(_HERE, "fonts", "DejaVuSans.ttf"),
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/Library/Fonts/DejaVuSans.ttf"],
    "DVSB": [os.path.join(_HERE, "fonts", "DejaVuSans-Bold.ttf"),
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/Library/Fonts/DejaVuSans-Bold.ttf"],
}
for _name, _paths in _FONT_CANDIDATES.items():
    for _p in _paths:
        if os.path.exists(_p := _p):
            pdfmetrics.registerFont(TTFont(_name, _p))
            break
    else:
        raise RuntimeError("DejaVu fonts not found. Put DejaVuSans.ttf and DejaVuSans-Bold.ttf in the ./fonts folder (free: https://dejavu-fonts.github.io)")
pdfmetrics.registerFontFamily("DVS", normal="DVS", bold="DVSB", italic="DVS", boldItalic="DVSB")

NAVY = colors.HexColor("#0B2545"); MID = colors.HexColor("#1355A0")
LIGHT = colors.HexColor("#DCE9F7"); GOLD = colors.HexColor("#C9A227")
GREEN = colors.HexColor("#1E8449"); RED = colors.HexColor("#C0392B")
GRAY = colors.HexColor("#6B7280"); ROW = colors.HexColor("#F3F6FB")
LINE = colors.HexColor("#C9D7E8"); INK = colors.HexColor("#111827")

W, H = A4
ML = MR = 13 * mm; MT = 19 * mm; MB = 14 * mm
CW = W - ML - MR


def P(t, size=8.2, bold=False, color=INK, align=TA_LEFT, leading=None):
    return Paragraph(t, ParagraphStyle("p", fontName="DVSB" if bold else "DVS",
                                       fontSize=size, textColor=color, alignment=align,
                                       leading=leading or size * 1.32))


def T(data, col_widths=None, fs=7.6, bold_rows=(), highlight_rows=(), aligns=None, pad=3.0):
    wrapped = []
    for r, row in enumerate(data):
        out = []
        for c_, cell in enumerate(row):
            a = (aligns[c_] if aligns else (TA_LEFT if c_ == 0 else TA_RIGHT))
            if r == 0:
                out.append(P(f"<b>{cell}</b>", fs, True, colors.white, TA_CENTER if c_ else TA_LEFT))
            else:
                out.append(P(f"<b>{cell}</b>" if r in bold_rows else str(cell), fs,
                             r in bold_rows, NAVY if r in highlight_rows else INK, a))
        wrapped.append(out)
    t = Table(wrapped, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW]),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
        + [("BACKGROUND", (0, r), (-1, r), LIGHT) for r in highlight_rows]))
    return t


def sect(num, title, sub=""):
    return [Table([[P(num, 11.5, True, colors.white, TA_CENTER),
                    P(f"<b>{title}</b>", 12, True, NAVY),
                    P(sub, 7.4, False, GRAY, TA_RIGHT)]],
                  colWidths=[12.5 * mm, CW - 12.5 * mm - 46 * mm, 46 * mm],
                  style=TableStyle([("BACKGROUND", (0, 0), (0, 0), NAVY),
                                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                    ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                                    ("LEFTPADDING", (1, 0), (1, 0), 8),
                                    ("LINEBELOW", (0, 0), (-1, -1), 1.6, GOLD)])),
            Spacer(1, 3.2 * mm)]


def f0(v):
    return f"{v:,.0f}" if v is not None else "—"


def f1(v):
    return f"{v:,.1f}" if v is not None else "—"


def rating(up):
    if up is None:
        return ("N/A", GRAY)
    if up >= 15:
        return ("BUY", GREEN)
    if up >= 5:
        return ("ACCUMULATE", colors.HexColor("#7A9A01"))
    if up >= -5:
        return ("HOLD", colors.HexColor("#B07514"))
    if up >= -15:
        return ("REDUCE", colors.HexColor("#C0392B"))
    return ("AVOID", RED)


def build_pdf(m):
    buf = io.BytesIO()
    v = m["val"]
    rt, rt_col = rating(v.get("upside"))

    def on_page(canv, doc):
        canv.saveState()
        canv.setFillColor(NAVY); canv.rect(0, H - 12.5 * mm, W, 12.5 * mm, fill=1, stroke=0)
        canv.setFillColor(GOLD); canv.rect(0, H - 13.3 * mm, W, 0.8 * mm, fill=1, stroke=0)
        canv.setFont("DVSB", 8.8); canv.setFillColor(colors.white)
        canv.drawString(ML, H - 8.2 * mm, f"{m['name'].upper()[:44]}  |  FINANCIAL MODEL & VALUATION")
        canv.setFont("DVS", 7); canv.setFillColor(colors.HexColor("#9DB8D6"))
        canv.drawRightString(W - MR, H - 8.2 * mm, "Data: Screener.in  |  ModelStudio")
        canv.setFillColor(NAVY); canv.rect(0, 0, W, 9 * mm, fill=1, stroke=0)
        canv.setFont("DVS", 6.3); canv.setFillColor(colors.HexColor("#B9CCE0"))
        canv.drawString(ML, 3.4 * mm, "Auto-generated model from Screener.in data | ₹ Cr unless stated | Illustrative — not investment advice")
        canv.setFont("DVSB", 7.5); canv.setFillColor(GOLD)
        canv.drawRightString(W - MR, 3.4 * mm, f"Page {doc.page}")
        canv.restoreState()

    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=ML, rightMargin=MR,
                          topMargin=MT, bottomMargin=MB, title=f"{m['name']} — Financial Model")
    doc.addPageTemplates([PageTemplate(id="all", frames=[Frame(ML, MB, CW, H - MT - MB)], onPage=on_page)])
    E = []

    # ---------------- PAGE 1: profile
    E.append(Spacer(1, 1.5 * mm))
    E.append(Table([[P("FINANCIAL MODELING &<br/>VALUATION REPORT", 19, True, colors.white),
                     P(rt, 17, True, NAVY, TA_CENTER)]],
                   colWidths=[CW - 46 * mm, 46 * mm], rowHeights=[24 * mm],
                   style=TableStyle([("BACKGROUND", (0, 0), (0, 0), NAVY),
                                     ("BACKGROUND", (1, 0), (1, 0), GOLD),
                                     ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                     ("LEFTPADDING", (0, 0), (-1, -1), 12)])))
    E.append(Spacer(1, 2.4 * mm))
    E.append(P(m["name"], 14.5, True, NAVY))
    if m["about"]:
        E.append(P(m["about"][:560] + ("…" if len(m["about"]) > 560 else ""), 7.6, False, INK, TA_JUSTIFY))
    E.append(Spacer(1, 2.2 * mm))
    up = v.get("upside")
    stats = [
        [P("CMP", 7, False, GRAY), P("FAIR VALUE", 7, False, GRAY), P("UPSIDE", 7, False, GRAY), P("MARKET CAP", 7, False, GRAY)],
        [P(f"₹{f0(m['cmp'])}", 12.5, True, NAVY), P(f"₹{f0(v.get('ps'))}", 12.5, True, rt_col),
         P(f"{up:+.1f}%" if up is not None else "—", 12.5, True, rt_col),
         P(f"₹{(m['mcap'] or 0)/1000:,.0f}K Cr", 12.5, True, NAVY)],
        [P("STOCK P/E", 7, False, GRAY), P("ROE", 7, False, GRAY), P("ROCE", 7, False, GRAY), P("DIVIDEND YIELD", 7, False, GRAY)],
        [P(f1(m["pe"]), 12.5, True, NAVY), P(f"{f1(m['roe'])}%", 12.5, True, NAVY),
         P(f"{f1(m['roce'])}%", 12.5, True, NAVY), P(f"{f1(m['dy'])}%", 12.5, True, NAVY)],
    ]
    E.append(Table(stats, colWidths=[CW / 4] * 4, style=TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, LINE), ("BACKGROUND", (0, 0), (-1, 0), ROW),
        ("BACKGROUND", (0, 2), (-1, 2), ROW), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)])))
    E.append(Spacer(1, 3 * mm))
    E += sect("01", "MODEL ASSUMPTIONS (AUTO-DERIVED FROM HISTORY)", "Base case")
    s = m["scen"]
    arows = [["Driver", "Bear", "Base", "Bull", "Basis"],
             ["Revenue growth (Y1, fades 7%/yr)", f"{s['Bear']['g']:.1f}%", f"{s['Base']['g']:.1f}%",
              f"{s['Bull']['g']:.1f}%", f"Blend of 5-yr CAGR ({f1(m['cagr5'])}%) & 3-yr CAGR ({f1(m['cagr3'])}%)"],
             ["Operating margin path", f"{(m['opm'][-1] or 0)-2:.1f}%", f"{(m['opm'][-1] or 0):.1f}%",
              f"{(m['opm'][-1] or 0)+2:.1f}%", "Last actual OPM ± 200 bps glide"],
             ["Tax rate", f"{m['med_tax']:.1f}%", f"{m['med_tax']:.1f}%", f"{m['med_tax']:.1f}%", "Median effective rate, last 6 yrs"],
             ["Capex (% of revenue)", f"{m['capex_pct']:.1f}%", f"{m['capex_pct']:.1f}%", f"{m['capex_pct']:.1f}%", "Avg. investing outflow, last 3 yrs"],
             ["Cost of equity (CAPM)", f"{m['ke']:.1f}%", f"{m['ke']:.1f}%", f"{m['ke']:.1f}%", "Rf 7.25% (10Y G-Sec) + β 1.0 × ERP 6.75%"],
             ["WACC / Terminal g", f"{m['wacc']:.1f}% / 5.0%", f"{m['wacc']:.1f}% / 5.0%", f"{m['wacc']:.1f}% / 5.0%", "Market-value weights, post-tax Kd"]]
    E.append(T(arows, col_widths=[CW * 0.26, CW * 0.10, CW * 0.10, CW * 0.10, CW * 0.44], fs=7.2,
               aligns=[TA_LEFT, TA_CENTER, TA_CENTER, TA_CENTER, TA_LEFT]))
    E.append(Spacer(1, 3 * mm))
    if m["shp"]["promoters"]:
        shp = m["shp"]
        latest = -1
        E.append(P("SHAREHOLDING (latest, %)", 8.4, True, NAVY))
        srows = [["Promoters", "FII", "DII", "Public"],
                 [f1(shp["promoters"][latest]), f1((shp["fii"] or [None])[latest]),
                  f1(shp["dii"][latest] if shp["dii"] else None), f1(shp["public"][latest] if shp["public"] else None)]]
        E.append(T(srows, col_widths=[CW / 4] * 4, fs=8.4, aligns=[TA_CENTER] * 4))
    E.append(PageBreak())

    # ---------------- PAGE 2: historicals + projections
    E += sect("02", "HISTORICAL FINANCIALS (PER SCREENER)", "₹ Cr")
    yrs = [y.replace("Mar ", "FY") for y in m["years"]]
    h = [["Particulars"] + yrs]
    h.append(["Revenue"] + [f0(x) for x in m["sales"]])
    h.append(["Operating Profit"] + [f0(x) for x in m["op"]])
    h.append(["OPM (%)"] + [f1(x) for x in m["opm"]])
    h.append(["Net Profit"] + [f0(x) for x in m["net_profit"]])
    h.append(["EPS (₹)"] + [f1(x) for x in m["eps"]])
    h.append(["Borrowings"] + [f0(x) for x in (m["borrowings"] or [None] * len(yrs))])
    h.append(["Tax rate (%)"] + [f1(x) for x in m["tax_rate"]])
    ncol = len(yrs) + 1
    E.append(T(h, col_widths=[CW * 0.20] + [CW * 0.80 / (ncol - 1)] * (ncol - 1), fs=6.9, bold_rows=(1, 3, 4)))
    E.append(Spacer(1, 3.2 * mm))
    E += sect("03", "PROJECTIONS — BASE CASE", "FY27E–FY31E")
    pb = m["proj"]["Base"]
    pr = [["Particulars"] + [r["yr"] for r in pb],
          ["Revenue"] + [f0(r["rev"]) for r in pb],
          ["  Growth (%)"] + [f1(r["gg"]) for r in pb],
          ["Operating Profit"] + [f0(r["ebitda"]) for r in pb],
          ["  Margin (%)"] + [f1(r["opm"]) for r in pb],
          ["PAT"] + [f0(r["pat"]) for r in pb],
          ["Capex"] + [f0(r["capex"]) for r in pb],
          ["FCFF"] + [f0(r["fcff"]) for r in pb]]
    E.append(T(pr, col_widths=[CW * 0.22] + [CW * 0.156] * 5, fs=7.2, bold_rows=(1, 3, 5, 7), highlight_rows=(7,)))
    E.append(Spacer(1, 2.6 * mm))
    sc = [["Scenario", "Rev CAGR", "FY31E Rev", "FY31E Op Profit", "FY31E PAT", "FY31E FCFF"]]
    for name in ("Bear", "Base", "Bull"):
        p = m["proj"][name]
        cagr = ((p[-1]["rev"] / m["sales"][-1]) ** 0.2 - 1) * 100
        sc.append([name, f"{cagr:.1f}%", f0(p[-1]["rev"]), f0(p[-1]["ebitda"]), f0(p[-1]["pat"]), f0(p[-1]["fcff"])])
    E.append(T(sc, col_widths=[CW * 0.16] + [CW * 0.168] * 5, fs=7.2, bold_rows=(2,),
               aligns=[TA_LEFT] + [TA_RIGHT] * 5))
    E.append(PageBreak())

    # ---------------- PAGE 3: valuation
    E += sect("04", f"VALUATION — {v.get('method', 'DCF').upper()}", "Fair value vs CMP")
    vrows = [["Component", "Value"]]
    if "ev_pg" in v:
        vrows += [["PV of explicit FCFF (5 yrs)", f"₹{f0(v['pv_exp'])} Cr"],
                  ["Terminal value — perpetuity (g=5%)", f"₹{f0(v['tv_pg'])} Cr"],
                  ["Terminal value — exit multiple", f"₹{f0(v['tv_em'])} Cr"],
                  ["Enterprise value (avg.)", f"₹{f0((v['ev_pg']+v['ev_em'])/2)} Cr"],
                  ["Equity value (net of debt)", f"₹{f0(v['eq'])} Cr"],
                  ["Implied price / share", f"₹{f0(v['ps'])}"],
                  ["CMP / Upside", f"₹{f0(m['cmp'])}  /  {up:+.1f}%"]]
    elif "g_pat" in v:
        vrows += [["Attributable EPS (P/E-implied)", f"₹{f1(v['eps_attrib'])}"],
                  ["Model earnings CAGR", f"{f1(v['g_pat'])}%"],
                  ["Exit P/E applied", f"{f1(v['exit_pe'])}x"],
                  ["Fair value (2-yr fwd, discounted @ Ke)", f"₹{f0(v['ps'])}"],
                  ["CMP / Upside", f"₹{f0(m['cmp'])}  /  {up:+.1f}%"]]
    else:
        vrows += [["Earnings growth (g)", f"{f1(v.get('g'))}%"],
                  ["Exit P/E", f"{f1(v.get('exit_pe'))}x"],
                  ["Fair value — P/E leg", f"₹{f0(v.get('ps_pe'))}"],
                  ["Fair value — justified P/BV leg", f"₹{f0(v.get('ps_pb'))}"],
                  ["Blended fair value", f"₹{f0(v.get('ps'))}"],
                  ["CMP / Upside", f"₹{f0(m['cmp'])}  /  {up:+.1f}%"]]
    vrows += [["Bear fair value", f"₹{f0(v.get('fair_bear'))}"],
              ["Bull fair value", f"₹{f0(v.get('fair_bull'))}"],
              ["Rating", rt]]
    E.append(T(vrows, col_widths=[CW * 0.55, CW * 0.45], fs=7.6, bold_rows=(len(vrows) - 3, len(vrows) - 1),
               highlight_rows=(len(vrows) - 4,), aligns=[TA_LEFT, TA_RIGHT]))
    E.append(Spacer(1, 3 * mm))
    if v.get("grid"):
        E.append(P(f"SENSITIVITY — {v.get('grid_y', 'WACC')} × {v.get('grid_x', 'g')}  (implied ₹/share)", 8.4, True, NAVY))
        g = v["grid"]
        grid_rows = [[v.get("grid_y", "Y") + " \\ " + v.get("grid_x", "X")] + [f"{x:.1f}" for x in v["tgs"]]]
        for wv, row in zip(v["waccs"], g):
            grid_rows.append([f"{wv:.1f}"] + [f0(x) for x in row])
        E.append(T(grid_rows, col_widths=[CW * 0.2] + [CW * 0.16] * 5, fs=7.2,
                   aligns=[TA_CENTER] * 6, bold_rows=(3,)))
    E.append(Spacer(1, 2.6 * mm))
    E.append(P("<b>Methodology:</b> " + {
        "dcf": "",
    }.get("x", "") +
        "Valuation method auto-selected by balance-sheet character: FCFF DCF for operating companies; exit-P/E earnings "
        "models for diversified/holdco balance sheets (where consolidated FCFF is distorted by financial-services flows); justified "
        "P/E+P/BV for lenders. All projections are driver-based extrapolations of reported history — review assumptions before use.",
        7.2, False, GRAY, TA_JUSTIFY))
    E.append(PageBreak())

    # ---------------- PAGE 4: charts + risks
    E += sect("05", "CHART PACK & DISCLOSURE", "Visual summary")
    img1 = charts_generic.chart_rev_margin(m)
    E.append(Image(io.BytesIO(img1.read()), width=CW, height=CW * 0.41))
    E.append(Spacer(1, 2.6 * mm))
    img2 = charts_generic.chart_fcf(m)
    E.append(Image(io.BytesIO(img2.read()), width=CW, height=CW * 0.39))
    E.append(Spacer(1, 2.6 * mm))
    img3 = charts_generic.chart_sensitivity(m)
    if img3:
        E.append(Image(io.BytesIO(img3.read()), width=CW * 0.86, height=CW * 0.86 * 0.45))
        E.append(Spacer(1, 2.6 * mm))
    E.append(HRFlowable(width="100%", thickness=1, color=GOLD))
    E.append(Spacer(1, 1.6 * mm))
    E.append(P("KEY RISKS & DISCLOSURE", 8, True, NAVY))
    E.append(P("Risks: extrapolation risk (history may not repeat), input risk (Screener aggregates may differ from company-reported "
               "segment economics), market risk (multiple compression), and model risk (simplified drivers; single-beta CAPM). "
               "This auto-generated report uses public data from Screener.in and generic assumptions; it is for education and screening "
               "only, is not a SEBI-registered research report, and is not investment advice. Verify all figures against official filings "
               "before any decision.", 6.9, False, GRAY, TA_JUSTIFY))
    doc.build(E)
    buf.seek(0)
    return buf
