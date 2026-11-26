# -*- coding: utf-8 -*-
"""ModelStudio — Flask app. Screener-powered financial models for any Indian company."""
import json
import os
import tempfile
import threading
import traceback
import hashlib

# Cloud servers often have read-only home folders; give matplotlib a writable cache.
os.environ.setdefault("MPLCONFIGDIR", os.path.join(tempfile.gettempdir(), "mplconfig"))
from flask import Flask, request, jsonify, send_file, send_from_directory
import scraper
from engine import build_model
import pdf_generic

app = Flask(__name__, static_folder="static", static_url_path="")
MODEL_CACHE = {}
MAX_CACHE = 60                      # keep memory small on free servers
PDF_LOCK = threading.Lock()         # matplotlib is not thread-safe: one PDF at a time
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR = os.path.join(BASE_DIR, "generated_reports")
RENDER_DIR = os.path.join(BASE_DIR, "static", "render")
os.makedirs(REPORTS_DIR, exist_ok=True)
os.makedirs(RENDER_DIR, exist_ok=True)


@app.get("/")
def home():
    return send_from_directory("static", "index.html")


@app.get("/healthz")
def healthz():
    return "ok", 200


@app.get("/api/search")
def api_search():
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify([])
    try:
        return jsonify(scraper.search_company(q)[:8])
    except Exception as e:
        return jsonify({"error": str(e)}), 502


def _norm(url):
    """Normalize to screener path form so relative/absolute variants share cache."""
    if url and "screener.in" in url:
        url = url.split("screener.in")[-1]
    return url.strip()


def _load(url):
    url = _norm(url)
    if url in MODEL_CACHE:
        return MODEL_CACHE[url]
    c = scraper.fetch_company(url)
    if not c.get("data", {}).get("sales"):
        raise ValueError("No financial data found for this company on Screener.")
    m = build_model(c)
    if len(MODEL_CACHE) >= MAX_CACHE:
        MODEL_CACHE.pop(next(iter(MODEL_CACHE)))
    MODEL_CACHE[url] = m
    return m


@app.get("/api/model")
def api_model():
    url = request.args.get("url", "").strip()
    if not url:
        return jsonify({"error": "Missing company url"}), 400
    try:
        m = _load(url)
        return jsonify(_json_safe(m))
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.get("/api/pdf")
def api_pdf():
    url = request.args.get("url", "").strip()
    try:
        m = _load(url)
        with PDF_LOCK:
            buf = pdf_generic.build_pdf(m)
        fname = m["name"].replace(" ", "_").replace(".", "") + "_Financial_Model.pdf"
        return send_file(buf, mimetype="application/pdf", as_attachment=True,
                         download_name=fname)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.get("/api/pdf_pages")
def api_pdf_pages():
    """Generate the PDF, save it to the workspace, render pages as PNGs for inline viewing
    (the preview iframe blocks real downloads — so we show the report inside the page)."""
    url = request.args.get("url", "").strip()
    try:
        m = _load(url)
        with PDF_LOCK:
            buf = pdf_generic.build_pdf(m)
        pdf_bytes = buf.read()
        fname = m["name"].replace(" ", "_").replace(".", "") + "_Financial_Model.pdf"
        # render pages to PNG for inline display
        tag = hashlib.md5(url.encode()).hexdigest()[:10]
        outdir = os.path.join(RENDER_DIR, tag)
        os.makedirs(outdir, exist_ok=True)
        import pymupdf
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        pages = []
        for i, page in enumerate(doc):
            fp = os.path.join(outdir, f"p{i+1}.png")
            page.get_pixmap(dpi=110).save(fp)
            pages.append(f"/render/{tag}/p{i+1}.png")
        doc.close()
        return jsonify({"pages": pages, "file": fname, "name": m["name"]})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


def _json_safe(m):
    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(x) for x in o]
        if isinstance(o, float):
            if o != o or o in (float("inf"), float("-inf")):
                return None
            return round(o, 4)
        return o
    keep = {k: m[k] for k in
            ("name", "about", "url", "is_fin", "years", "sales", "op", "opm", "net_profit",
             "eps", "borrowings", "dep", "interest", "tax_rate", "ratios", "cmp", "mcap",
             "pe", "bv", "roe", "roce", "dy", "cagr5", "cagr3", "med_opm", "med_tax", "kd",
             "scen", "proj", "wacc", "ke", "tg", "exit_mult", "val", "shp", "capex_pct",
             "dep_pct", "wc_pct")}
    return clean(keep)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=False)
