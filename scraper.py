# -*- coding: utf-8 -*-
"""Screener.in scraper — pulls company fundamentals for any listed Indian company."""
import re
import time
import requests
from bs4 import BeautifulSoup

BASE = "https://www.screener.in"
HDRS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
_cache = {}


def _get(url):
    if url in _cache:
        return _cache[url]
    r = requests.get(url, headers=HDRS, timeout=25)
    r.raise_for_status()
    _cache[url] = r.text
    time.sleep(0.4)
    return _cache[url]


def search_company(query):
    """Autocomplete: returns list of {name, url}."""
    r = requests.get(f"{BASE}/api/company/search/?q={query}", headers=HDRS, timeout=15)
    r.raise_for_status()
    return r.json()


def _num(s):
    """Parse screener-style number -> float or None."""
    if s is None:
        return None
    s = s.replace(",", "").replace("%", "").strip()
    if s in ("", "-", "--"):
        return None
    m = re.match(r"^(-?[\d.]+)$", s)
    return float(s) if m else None


def _parse_table(section):
    """Parse a screener table section into {headers: [...], rows: {name: [values]}}."""
    table = section.find("table")
    if not table:
        return None
    headers = [th.get_text(strip=True) for th in table.select("thead th")][1:]
    headers = [h for h in headers if h]
    rows = {}
    for tr in table.select("tbody tr"):
        tds = tr.find_all("td")
        if not tds:
            continue
        name = tds[0].get_text(strip=True).rstrip("+").strip()
        vals = [_num(td.get_text(strip=True)) for td in tds[1:]]
        vals = (vals + [None] * len(headers))[: len(headers)]
        if name:
            rows[name] = vals
    return {"headers": headers, "rows": rows}


def fetch_company(symbol_or_url, consolidated=True):
    """Fetch full company page. Returns structured dict."""
    u = (symbol_or_url or "").strip()
    if "screener.in" in u:                       # full URL passed → keep only the path
        u = u.split("screener.in")[-1]
    if u.startswith("/"):
        url = BASE + u
        html = _get(url)
        return _parse_page(html, url)
    else:
        sym = symbol_or_url.upper().strip()
        url = f"{BASE}/company/{sym}/consolidated/" if consolidated else f"{BASE}/company/{sym}/"
        html = _get(url)
        soup0 = BeautifulSoup(html, "html.parser")
        # fall back to standalone if consolidated page empty
        if consolidated and not soup0.select_one("#profit-loss table"):
            url = f"{BASE}/company/{sym}/"
            html = _get(url)
        return _parse_page(html, url)
    html = _get(url)
    soup0 = BeautifulSoup(html, "html.parser")
    if consolidated and "consolidated" not in url and not soup0.select_one("#profit-loss table"):
        url = url.rstrip("/") + "/consolidated/"
        html = _get(url)
    return _parse_page(html, url)


def _parse_page(html, url):
    soup = BeautifulSoup(html, "html.parser")
    out = {"url": url, "ok": True}

    # --- name & about
    h1 = soup.find("h1")
    out["name"] = h1.get_text(strip=True) if h1 else "Unknown"
    about = soup.select_one(".company-info .about, .company-profile .about")
    out["about"] = about.get_text(" ", strip=True) if about else ""
    links = [a.get_text(strip=True) for a in soup.select(".company-links a")]
    out["links"] = links

    # --- top ratios
    ratios = {}
    for li in soup.select("ul#top-ratios li"):
        name_el = li.select_one(".name")
        num_el = li.select_one(".number")
        if name_el and num_el:
            ratios[name_el.get_text(strip=True)] = _num(num_el.get_text(strip=True))
    out["ratios"] = ratios

    # --- sections
    for sec_id, key in [("profit-loss", "pl"), ("balance-sheet", "bs"),
                        ("cash-flow", "cf"), ("shareholding", "shp")]:
        sec = soup.find("section", id=sec_id)
        if sec:
            if key == "shareholding":
                holders = [h for h in sec.find_all("div", class_="responsive-holder") if h.find("table")]
                parsed = [_parse_table(h) for h in holders]
                parsed = [p for p in parsed if p]
                out[key] = parsed[-1] if parsed else None
            else:
                out[key] = _parse_table(sec)

    # --- key derived metrics
    pl, bs, cf = out.get("pl"), out.get("bs"), out.get("cf")
    d = {}
    if pl:
        d["years"] = [h.replace("Mar ", "FY") for h in pl["headers"]]
        d["sales"] = pl["rows"].get("Sales") or pl["rows"].get("Revenue") or []
        d["op_profit"] = pl["rows"].get("Operating Profit") or []
        d["opm"] = pl["rows"].get("OPM %") or []
        d["other_income"] = pl["rows"].get("Other Income") or []
        d["interest"] = pl["rows"].get("Interest") or []
        d["depreciation"] = pl["rows"].get("Depreciation") or []
        d["pbt"] = pl["rows"].get("Profit before tax") or []
        d["net_profit"] = pl["rows"].get("Net Profit") or []
        d["eps"] = pl["rows"].get("EPS in Rs") or []
        d["tax_rate"] = [None] * len(d["years"])
        # derive tax rate: tax% = 1 - NP/PBT (adjusted for other income)
        for i, (pbt, np_) in enumerate(zip(d["pbt"], d["net_profit"])):
            if pbt and np_ is not None and pbt > 0:
                d["tax_rate"][i] = max(0.0, min(60.0, (1 - np_ / pbt) * 100))
    if bs:
        d["borrowings"] = bs["rows"].get("Borrowings") or []
        d["reserves"] = bs["rows"].get("Reserves") or []
        d["share_capital"] = bs["rows"].get("Equity Capital") or []
        d["investments"] = bs["rows"].get("Investments") or []
    if cf:
        d["cfo"] = cf["rows"].get("Cash from Operating Activity") or []
        d["cfi"] = cf["rows"].get("Cash from Investing Activity") or []
        d["cff"] = cf["rows"].get("Cash from Financing Activity") or []
    if out.get("shp"):
        srows = out["shp"]["rows"]
        def pick(*names):
            for n in names:
                if n in srows:
                    return srows[n]
            return None
        d["promoters"] = pick("Promoters", "Promoter") or []
        d["fii"] = pick("FIIs", "FII", "Foreign Institutions") or []
        d["dii"] = pick("DIIs", "DII", "Domestic Institutions") or []
        d["public"] = pick("Public", "Public & Others") or []
        d["shp_years"] = out["shp"]["headers"]
    out["data"] = d
    return out


if __name__ == "__main__":
    import json
    c = fetch_company("GRASIM")
    print("Name:", c["name"])
    print("Ratios:", json.dumps(c["ratios"], indent=1)[:500])
    print("P&L years:", c["data"]["years"])
    print("Sales:", c["data"]["sales"])
    print("OPM:", c["data"]["opm"])
    print("Net profit:", c["data"]["net_profit"])
    print("Borrowings:", c["data"].get("borrowings"))
    print("CFO:", c["data"].get("cfo"))
    print("Tax rate:", c["data"].get("tax_rate"))
    print("Promoters:", c["data"].get("promoters"))
