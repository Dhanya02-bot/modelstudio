# -*- coding: utf-8 -*-
"""Generic financial-model engine: projections, scenarios, DCF, sensitivity — from Screener data."""
import math

RF = 7.25          # India 10Y G-Sec (Nov-2026)
ERP = 6.75         # India equity risk premium
TG = 5.0           # terminal growth %
EXIT_MULT = 12.0   # exit EV/EBITDA


def _clean(series, n=None):
    s = [v for v in series if v is not None]
    return s[-n:] if n else s


def _cagr(end, start, years):
    if not start or not end or start <= 0 or end <= 0 or years <= 0:
        return None
    return ((end / start) ** (1 / years) - 1) * 100


def _med(vals):
    v = sorted(x for x in vals if x is not None)
    return v[len(v) // 2] if v else None


def build_model(c, wacc_override=None, tg_override=None, exit_mult=EXIT_MULT):
    """c = scraper.fetch_company() output. Returns full model dict."""
    d, r = c["data"], c["ratios"]
    is_fin = bool(d.get("op_profit")) is False and bool(_fin_profit(c))
    years_full = d.get("years", [])
    # drop TTM column for modeling; keep last 6 fiscal years
    fy_idx = [i for i, y in enumerate(years_full) if "TTM" not in y.upper()]
    yrs = [years_full[i] for i in fy_idx][-6:]
    def col(series): return [series[i] for i in fy_idx][-6:] if series else []

    sales = col(d.get("sales"))
    op = col(d.get("op_profit"))
    if not op or all(v is None for v in op):
        finp = _fin_profit(c)
        op = col(finp)
        is_fin = True
    opm = col(d.get("opm"))
    if not opm or all(v is None for v in opm):
        opm = [round(o / s * 100, 1) if s and o else None for o, s in zip(op, sales)]
    np_ = col(d.get("net_profit"))
    dep = col(d.get("depreciation"))
    intr = col(d.get("interest"))
    oth = col(d.get("other_income"))
    taxr = col(d.get("tax_rate"))
    eps = col(d.get("eps"))
    borr = col(d.get("borrowings"))
    cmp_ = r.get("Current Price"); mcap = r.get("Market Cap")
    pe = r.get("Stock P/E"); bv = r.get("Book Value"); roe = r.get("ROE"); roce = r.get("ROCE")
    dy = r.get("Dividend Yield")

    # ---------- historical analytics
    cagr5 = _cagr(sales[-1], sales[0], len(sales) - 1) if len(sales) >= 2 else None
    cagr3 = _cagr(sales[-1], sales[-4], 3) if len(sales) >= 4 else cagr5
    med_opm = _med([m for m in opm if m is not None])
    med_tax = _med([t for t in taxr if t is not None]) or 25.0
    kd = None
    if intr and borr and borr[-1] and borr[-1] > 0:
        kd = min(14.0, max(4.0, (intr[-1] or 0) / borr[-1] * 100))
    kd = kd or 8.5

    # ---------- scenario drivers
    g0 = _blend(cagr5, cagr3)
    base_g = min(22.0, max(3.0, g0))          # clamp to sensible band
    last_opm = (opm[-1] if opm and opm[-1] else med_opm) or 15.0
    scen = {
        "Bear": {"g": max(1.0, base_g * 0.65 - 1.5), "opm_d": -2.0},
        "Base": {"g": base_g, "opm_d": 0.0},
        "Bull": {"g": min(30.0, base_g * 1.3 + 2.0), "opm_d": 2.0},
    }
    dep_pct = _pct(dep, sales) or 4.0
    oth_pct = _pct(oth, sales) or 1.0
    capex_pct = _capex_pct(c) or 6.0
    wc_pct = 6.0

    # ---------- WACC
    ke = RF + 1.0 * ERP
    net_debt = (borr[-1] if borr and borr[-1] else 0.0)
    ev_mkt = (mcap or 0.0) + net_debt
    wd = min(0.45, net_debt / ev_mkt) if ev_mkt > 0 else 0.25
    wacc = wacc_override or round(ke * (1 - wd) + kd * (1 - med_tax / 100) * wd, 1)
    wacc = max(9.0, min(16.0, wacc))
    tg = tg_override if tg_override is not None else TG

    # ---------- projections
    last_b = borr[-1] if borr and borr[-1] else 0.0
    def project(g, opm_d):
        rev, rows = sales[-1], []
        for i in range(5):
            gg = g * (1 - 0.07 * i)                    # gentle fade
            rev = rev * (1 + gg / 100)
            m = last_opm + opm_d * (i + 1) / 5
            ebitda = rev * m / 100
            dp = rev * dep_pct / 100
            ebit = ebitda - dp
            interest = last_b * (1 + g / 100) ** i * kd / 100
            pbt = ebit - interest + rev * oth_pct / 100
            pat = max(0.0, pbt * (1 - med_tax / 100))
            capex = rev * capex_pct / 100
            dwc = (rev - (rows[-1]["rev"] if rows else sales[-1])) * wc_pct / 100
            fcff = ebit * (1 - med_tax / 100) + dp - capex - dwc
            rows.append({"yr": f"FY{27+i}E", "rev": rev, "gg": gg, "ebitda": ebitda,
                         "opm": m, "dep": dp, "ebit": ebit, "int": interest,
                         "pat": pat, "capex": capex, "dwc": dwc, "fcff": fcff})
        return rows

    proj = {k: project(v["g"], v["opm_d"]) for k, v in scen.items()}

    # ---------- valuation (method auto-selected by balance-sheet character)
    debt_intensity = (net_debt / sales[-1]) if sales and sales[-1] else 0.0
    if is_fin:
        val = _fin_valuation(sales, np_, eps, cmp_, ke, roe, bv, proj)
        val["method"] = "Justified P/E + P/BV (financials)"
    elif debt_intensity > 0.9:
        val = _earnings_valuation(proj, cmp_, pe, ke, mcap, g0=base_g)
        val["method"] = "Earnings Multiple — Exit P/E (diversified/holdco)"
    else:
        vd = _dcf(proj, wacc, tg, exit_mult, net_debt, mcap, cmp_)
        ve = _earnings_valuation(proj, cmp_, pe, ke, mcap, g0=base_g)
        val = dict(ve)  # grid_x/y labels from earnings method get overridden below
        if vd.get("ps") and vd["ps"] > 0 and ve.get("ps"):
            # triangulate: 50% intrinsic DCF + 50% earnings-multiple persistence
            val["ps"] = 0.5 * vd["ps"] + 0.5 * ve["ps"]
            val["upside"] = (val["ps"] / cmp_ - 1) * 100 if cmp_ else None
            val["fair_bear"] = 0.5 * (vd.get("fair_bear") or vd["ps"]) + 0.5 * (ve.get("fair_bear") or ve["ps"])
            val["fair_bull"] = 0.5 * (vd.get("fair_bull") or vd["ps"]) + 0.5 * (ve.get("fair_bull") or ve["ps"])
            val["dcf_ps"] = vd["ps"]; val["em_ps"] = ve["ps"]
        elif vd.get("ps"):
            val.update({"ps": vd["ps"], "upside": vd["upside"],
                        "fair_bear": vd.get("fair_bear"), "fair_bull": vd.get("fair_bull")})
        # carry DCF internals + grid for display
        for k in ("pv_exp", "tv_pg", "tv_em", "ev_pg", "ev_em", "eq", "grid", "waccs", "tgs"):
            if vd.get(k) is not None:
                val[k] = vd[k]
        val["grid_x"] = "Terminal growth (%)"; val["grid_y"] = "WACC (%)"
        val["method"] = "DCF × Earnings-Multiple Blend (50/50)"
    val["debt_intensity"] = debt_intensity

    return {
        "name": c["name"], "about": c.get("about", ""), "url": c["url"],
        "is_fin": is_fin, "years": yrs, "sales": sales, "op": op, "opm": opm,
        "net_profit": np_, "eps": eps, "borrowings": borr, "dep": dep, "interest": intr,
        "tax_rate": taxr,
        "ratios": r, "cmp": cmp_, "mcap": mcap, "pe": pe, "bv": bv, "roe": roe, "roce": roce, "dy": dy,
        "cagr5": cagr5, "cagr3": cagr3, "med_opm": med_opm, "med_tax": med_tax, "kd": kd,
        "scen": scen, "proj": proj, "wacc": wacc, "ke": ke, "tg": tg, "exit_mult": exit_mult,
        "val": val,
        "shp": {"promoters": d.get("promoters"), "fii": d.get("fii"), "dii": d.get("dii"),
                "public": d.get("public"), "years": d.get("shp_years")},
        "capex_pct": capex_pct, "dep_pct": dep_pct, "wc_pct": wc_pct,
        "promoters_latest": (d.get("promoters") or [None])[-1],
    }


def _fin_profit(c):
    pl = c.get("pl")
    if pl:
        return pl["rows"].get("Financing Profit") or []
    return []


def _blend(a, b):
    if a is None and b is None:
        return 8.0
    if a is None:
        return b
    if b is None:
        return a
    return 0.5 * a + 0.5 * b


def _pct(num, den):
    pairs = [(n, d) for n, d in zip(num[-3:], den[-3:]) if n is not None and d]
    if not pairs:
        return None
    return sum(n / d * 100 for n, d in pairs) / len(pairs)


def _capex_pct(c):
    cf = c.get("cf")
    if not cf:
        return None
    cfi = cf["rows"].get("Cash from Investing Activity") or []
    fixed = cf["rows"].get("Fixed Assets Purchased") or []
    sal = (c["data"].get("sales") or [])
    pairs = []
    src = fixed if any(fixed) else cfi
    for i in range(min(3, len(src))):
        i1 = len(src) - 1 - i
        if i1 < len(sal) and sal[i1] and src[i1]:
            pairs.append(abs(src[i1]) / sal[i1] * 100)
    return min(15.0, sum(pairs) / len(pairs)) if pairs else None


def _dcf(proj, wacc, tg, exit_mult, net_debt, mcap, cmp_):
    base = proj["Base"]
    w, g = wacc / 100, tg / 100
    dfs = [1 / (1 + w) ** (i + 1) for i in range(5)]
    pv_exp = sum(r["fcff"] * df for r, df in zip(base, dfs))
    tv_pg = base[-1]["fcff"] * (1 + g) / max(0.02, w - g)
    tv_em = base[-1]["ebitda"] * exit_mult
    ev_pg = pv_exp + tv_pg * dfs[-1]
    ev_em = pv_exp + tv_em * dfs[-1]
    eq_pg = ev_pg - net_debt
    eq_em = ev_em - net_debt
    eq = (eq_pg + eq_em) / 2
    shares = mcap / cmp_ if (mcap and cmp_) else None
    ps = eq / shares if shares else None
    ps_pg = eq_pg / shares if shares else None
    ps_em = eq_em / shares if shares else None
    # scenario fair values
    def fair(p):
        pv = sum(r["fcff"] * df for r, df in zip(p, dfs))
        tv = p[-1]["fcff"] * (1 + g) / max(0.02, w - g)
        e = (pv + tv * dfs[-1]) - net_debt
        return e / shares if shares else None
    # sensitivity
    grid, waccs, tgs = [], [wacc - 1.0, wacc - 0.5, wacc, wacc + 0.5, wacc + 1.0], [tg - 1.0, tg - 0.5, tg, tg + 0.5, tg + 1.0]
    for ww in waccs:
        row = []
        for gg in tgs:
            ww2, gg2 = max(7.0, ww) / 100, max(2.5, gg) / 100
            dfs2 = [1 / (1 + ww2) ** (i + 1) for i in range(5)]
            pv2 = sum(r["fcff"] * df for r, df in zip(base, dfs2))
            tv2 = base[-1]["fcff"] * (1 + gg2) / max(0.02, ww2 - gg2)
            tv3 = base[-1]["ebitda"] * exit_mult
            e2 = ((pv2 + tv2 * dfs2[-1]) + (pv2 + tv3 * dfs2[-1])) / 2 - net_debt
            row.append(e2 / shares if shares else None)
        grid.append(row)
    return {"pv_exp": pv_exp, "tv_pg": tv_pg, "tv_em": tv_em, "ev_pg": ev_pg, "ev_em": ev_em,
            "eq": eq, "ps": ps, "ps_pg": ps_pg, "ps_em": ps_em, "shares": shares,
            "fair_bear": fair(proj["Bear"]), "fair_bull": fair(proj["Bull"]),
            "grid": grid, "waccs": waccs, "tgs": tgs,
            "upside": (ps / cmp_ - 1) * 100 if ps and cmp_ else None}


def _earnings_valuation(proj, cmp_, pe, ke, mcap, g0):
    """For diversified/holdco balance sheets where consolidated FCFF is distorted by
    financial-services flows: value on attributable earnings with multiple persistence."""
    if not cmp_:
        return {"ps": None, "upside": None}
    eps_attrib = cmp_ / pe if (pe and pe > 0 and pe < 200) else None
    shares = mcap / cmp_ if (mcap and cmp_) else None
    if not eps_attrib and shares:
        pat0 = proj["Base"][0]["pat"]
        eps_attrib = pat0 / shares
    if not eps_attrib:
        return {"ps": None, "upside": None}
    # PAT growth path from base scenario
    pats = [r["pat"] for r in proj["Base"]]
    g_pat = min(25.0, max(4.0, _cagr(pats[-1], pats[0], 4) or g0))
    exit_pe = min(max(pe or 20.0, 12.0), 40.0)
    ke_d = ke / 100
    fair = eps_attrib * (1 + g_pat / 100) ** 2 * exit_pe / (1 + ke_d) ** 2
    # bear / bull via PAT growth delta
    def fair_g(gg, xpe):
        return eps_attrib * (1 + gg / 100) ** 2 * xpe / (1 + ke_d) ** 2
    # sensitivity grid: exit P/E × earnings CAGR
    pes = [exit_pe - 6, exit_pe - 3, exit_pe, exit_pe + 3, exit_pe + 6]
    gs = [g_pat - 3, g_pat - 1.5, g_pat, g_pat + 1.5, g_pat + 3]
    grid = [[fair_g(max(2.0, gg), max(8.0, p)) for gg in gs] for p in pes]
    return {"ps": fair, "eps_attrib": eps_attrib, "g_pat": g_pat, "exit_pe": exit_pe,
            "fair_bear": fair_g(max(2.0, g_pat * 0.6), exit_pe * 0.8),
            "fair_bull": fair_g(min(28.0, g_pat * 1.35), exit_pe * 1.15),
            "grid": grid, "waccs": pes, "tgs": gs,
            "grid_x": "Earnings CAGR (%)", "grid_y": "Exit P/E (x)",
            "upside": (fair / cmp_ - 1) * 100}


def _fin_valuation(sales, np_, eps, cmp_, ke, roe, bv, proj):
    """Financial cos: justified P/E on forward EPS discounted + justified P/B cross-check."""
    g = 0.5 * ((_cagr(sales[-1], sales[0], len(sales) - 1) or 10)) + 5.0
    g = min(18.0, max(4.0, g))
    e0 = eps[-1] if eps and eps[-1] else (np_[-1] if np_ else None)
    if not e0:
        return {"ps": None, "upside": None}
    fwd_eps = [e0 * (1 + g / 100) ** i for i in range(1, 4)]
    exit_pe = 18.0
    fair = fwd_eps[-1] * exit_pe / (1 + ke / 100) ** 2.0
    jb = None
    if roe and bv and bv > 0:
        jpbv = max(0.5, (roe / 100 - 0.05) / max(0.03, ke / 100 - 0.05))
        jb = bv * jpbv * (1 + g / 100) ** 1.5 / (1 + ke / 100) ** 1.5
    ps = (fair + jb) / 2 if jb else fair
    # sensitivity grid: exit P/E × growth
    pes = [exit_pe - 4, exit_pe - 2, exit_pe, exit_pe + 2, exit_pe + 4]
    gs = [g - 3, g - 1.5, g, g + 1.5, g + 3]
    grid = []
    for p_ in pes:
        row = []
        for gg in gs:
            fe = e0 * (1 + max(2.0, gg) / 100) ** 3
            f = fe * max(8.0, p_) / (1 + ke / 100) ** 2.0
            if jb:
                row.append((f + jb) / 2)
            else:
                row.append(f)
        grid.append(row)
    return {"ps": ps, "ps_pe": fair, "ps_pb": jb, "g": g, "exit_pe": exit_pe,
            "fwd_eps": fwd_eps, "ke": ke, "grid": grid, "waccs": pes, "tgs": gs,
            "grid_x": "Earnings growth (%)", "grid_y": "Exit P/E (x)",
            "fair_bear": grid[0][0], "fair_bull": grid[-1][-1],
            "upside": (ps / cmp_ - 1) * 100 if cmp_ else None}
