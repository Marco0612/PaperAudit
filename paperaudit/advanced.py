"""Chequeos avanzados: tablas del PDF, re-análisis desde conteos, GRIM, Crossref, objetos R y ejecución de código."""
import math
import os
import re
import subprocess
import sys
import tempfile
import shutil
from pathlib import Path

import pandas as pd


def _is_text(col):
    return not pd.api.types.is_numeric_dtype(col) and not pd.api.types.is_bool_dtype(col)
import pymupdf
from scipy import stats

from .extract import Cell, Derived

FRAC = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*$")
PCT = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*%\s*$")
NUMC = re.compile(r"^\s*-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*%?\s*$")


def _num(s):
    if s is None:
        return None
    s = str(s).strip().replace(",", "")
    s = s.rstrip("%").strip()
    try:
        return float(s)
    except ValueError:
        return None


# ------------------------------------------------------------------ 1) Tablas dentro del PDF
def pdf_tables(pdf_path: Path, source: str):
    """Extrae las tablas del PDF como celdas con coordenadas y revisa su consistencia interna."""
    cells, issues, oks, found = [], [], [], []
    try:
        doc = pymupdf.open(pdf_path)
    except Exception:
        return cells, issues, oks, found
    k, scanned = 0, 0
    for pno, page in enumerate(doc, start=1):
        if pno > 30 or scanned >= 6 or not re.search(r"(^|\n)\s*(Table|TABLE)\s+S?\d+\s*[.:|]", page.get_text()):
            continue
        scanned += 1
        try:
            tabs = page.find_tables().tables
        except Exception:
            continue
        for t in tabs:
            try:
                rows = t.extract()
            except Exception:
                continue
            if not rows or len(rows) < 2 or max(len(r) for r in rows) < 2:
                continue
            k += 1
            name = f"{source} p.{pno}, tabla PDF {k}"
            found.append({"where": name, "rows": len(rows), "cols": max(len(r) for r in rows), "bbox": [round(x, 1) for x in t.bbox]})
            header = [str(c or "").replace("\n", " ").strip() for c in rows[0]]
            for ri, r in enumerate(rows[1:], start=2):
                label = " ".join(str(c or "").replace("\n", " ") for c in r[:2])[:80]
                for ci, c in enumerate(r):
                    txt = str(c or "").replace("\n", " ").strip()
                    col = header[ci] if ci < len(header) and header[ci] else f"col{ci+1}"
                    m = FRAC.match(txt)
                    v = _num(txt) if NUMC.match(txt) else None
                    if m:
                        v = float(m.group(1))
                    if v is not None:
                        cells.append(Cell(name, "", ri, col, v, f"{label} {col}"))
                    if m and ci + 1 < len(r):
                        p = PCT.match(str(r[ci + 1] or "").strip())
                        kk, nn = int(m.group(1)), int(m.group(2))
                        if p and nn:
                            calc, rep = 100 * kk / nn, float(p.group(1))
                            dec = len(p.group(1).split(".")[1]) if "." in p.group(1) else 0
                            if abs(calc - rep) > 0.5 * 10 ** -dec + 0.6:
                                issues.append({"type": "Porcentaje de tabla no cuadra con su conteo", "severity": "alta",
                                               "where": f"{name}, fila {ri}", "detail": f"{kk}/{nn} = {calc:.1f}% pero la tabla dice {rep}%",
                                               "quote": f"{kk}/{nn} {rep}%", "source": source, "page": pno})
                            else:
                                oks.append(f"{name}, fila {ri}: {kk}/{nn} = {calc:.1f}% ≈ {rep}% ✓")
    return cells, issues, oks, found


# ------------------------------------------------------------------ 2) Re-análisis desde conteos
def reanalysis(tables):
    """tables: lista de (rel, sheet, title, df, first). Rehace pruebas estadísticas cuando hay conteos o frecuencias."""
    derived, oks, notes = [], [], []
    for rel, sheet, title, df, _ in tables:
        where = f"{rel}{' [' + sheet + ']' if sheet else ''}"
        cols = [str(c) for c in df.columns]
        low = {c: c.lower() for c in cols}
        num = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
        # (a) grupos con frecuencia + denominador: <g>_frequency y <g>_(n|chromosomes|total)
        groups = {}
        for c in num:
            m = re.match(r"(.+?)_(frequency|freq|proportion|prop)$", str(c).lower())
            if m:
                g = m.group(1)
                den = next((d for d in num if re.match(re.escape(g) + r"_(n|chromosomes|alleles|total|people|participants)$", str(d).lower())), None)
                if den is not None:
                    groups[g] = (c, den)
        if len(groups) >= 2:
            gnames = list(groups)
            label_col = next((c for c in df.columns if _is_text(df[c])), None)
            g0 = gnames[0]
            for g1 in gnames[1:]:
                for idx, row in df.iterrows():
                    p0, n0 = row[groups[g0][0]], row[groups[g0][1]]
                    p1, n1 = row[groups[g1][0]], row[groups[g1][1]]
                    if any(pd.isna(x) for x in (p0, n0, p1, n1)) or not n0 or not n1:
                        continue
                    a, b = round(p0 * n0), round(p1 * n1)
                    table = [[a, n0 - a], [b, n1 - b]]
                    try:
                        chi2, p, _, _ = stats.chi2_contingency(table, correction=False)
                        orr = (a * (n1 - b)) / max(b * (n0 - a), 1e-9)
                    except ValueError:
                        continue
                    lab = row[label_col] if label_col else f"fila {idx}"
                    msg = (f"{where}, fila {idx} ({lab}): {g0} {a}/{int(n0)} vs {g1} {b}/{int(n1)} → "
                           f"χ²(1) = {chi2:.2f}, p = {p:.2g}, OR = {orr:.2f}")
                    notes.append(msg)
                    derived += [Derived(rel, sheet, f"χ² recalculado {lab} {g0} vs {g1} = {chi2:.2f}", chi2),
                                Derived(rel, sheet, f"OR recalculado {lab} {g0} vs {g1} = {orr:.2f}", orr),
                                Derived(rel, sheet, f"p recalculado {lab} {g0} vs {g1} = {p:.2g}", p)]
        # (b) frecuencia ± error con n personas: ¿el ± es el error estándar?
        fcol = next((c for c in num if "freq" in str(c).lower()), None)
        pmcol = next((c for c in num if re.search(r"(plus_minus|se$|std_err|sem)", str(c).lower())), None)
        ncol = next((c for c in num if re.search(r"(people|^n$|participants|subjects|patients)", str(c).lower())), None)
        if fcol is not None and pmcol is not None and ncol is not None:
            for idx, row in df.iterrows():
                p, pm, n = row[fcol], row[pmcol], row[ncol]
                if pd.isna(p) or pd.isna(pm) or not n:
                    continue
                se1, se2 = math.sqrt(p * (1 - p) / n), math.sqrt(p * (1 - p) / (2 * n))
                best = min((abs(se1 - pm), "√(p(1-p)/n)", se1), (abs(se2 - pm), "√(p(1-p)/2n) (alelos)", se2))
                if best[0] <= 0.006:
                    oks.append(f"{where}, fila {idx}: el ± {pm} coincide con el error estándar {best[1]} = {best[2]:.3f}")
                else:
                    notes.append(f"{where}, fila {idx}: el ± {pm} no coincide con ningún error estándar binomial ({se1:.3f} o {se2:.3f})")
        # (c) casos / en riesgo en grupos ordenados → prueba de homogeneidad y de tendencia
        cases = next((c for c in num if re.search(r"(cases|events|incident)", str(c).lower())), None)
        risk = next((c for c in num if re.search(r"(at_risk|participants|total|^n$)", str(c).lower()) and c != cases), None)
        if cases is not None and risk is not None and 2 <= len(df) <= 20:
            x = df[cases].astype(float).values
            n = df[risk].astype(float).values
            if (x <= n).all() and n.min() > 0:
                chi2, p, dof, _ = stats.chi2_contingency([x, n - x], correction=False)
                sc = list(range(len(x)))
                pbar = x.sum() / n.sum()
                tnum = sum(xi * si for xi, si in zip(x, sc)) - pbar * sum(ni * si for ni, si in zip(n, sc))
                tden = pbar * (1 - pbar) * (sum(ni * si * si for ni, si in zip(n, sc)) - sum(ni * si for ni, si in zip(n, sc)) ** 2 / n.sum())
                ztr = tnum / math.sqrt(tden) if tden > 0 else 0
                ptr = 2 * stats.norm.sf(abs(ztr))
                rates = ", ".join(f"{100*a/b:.1f}%" for a, b in zip(x, n))
                notes.append(f"{where}: tasas {rates}; homogeneidad χ²({dof}) = {chi2:.2f}, p = {p:.2g}; tendencia (Cochran-Armitage) z = {ztr:.2f}, p = {ptr:.2g}")
                derived += [Derived(rel, sheet, f"p de tendencia recalculado = {ptr:.2g}", ptr),
                            Derived(rel, sheet, f"χ² de homogeneidad recalculado = {chi2:.2f}", chi2)]
    return derived, oks, notes


# ------------------------------------------------------------------ 3) GRIM
GRIM_RE = re.compile(r"mean[^.;]{0,60}?(\d+\.\d{2,})\s*(?:±|\+/-|\(SD|, SD)[^.;]{0,80}?\b[nN]\s*=\s*(\d{1,3})\b")


def grim(sentences):
    """Prueba GRIM: ¿es posible esa media con ese n si los datos son enteros? Solo aplica con n pequeño."""
    issues, oks = [], []
    for s in sentences:
        for m in GRIM_RE.finditer(s.text):
            mean, n = m.group(1), int(m.group(2))
            dec = len(mean.split(".")[1])
            if n >= 10 ** dec or n == 0:
                continue
            v = float(mean)
            k = round(v * n)
            ok = any(abs(round((k + d) / n, dec) - v) < 1e-9 for d in (-1, 0, 1))
            if ok:
                oks.append(f"{s.loc()}: media {mean} con n = {n} es aritméticamente posible (GRIM)")
            else:
                issues.append({"type": "Media imposible con ese n (GRIM)", "severity": "media", "where": s.loc(),
                               "detail": f"Ninguna suma entera dividida entre {n} redondea a {mean}. Si los datos son enteros (escalas, conteos), la media reportada es imposible.",
                               "quote": m.group(0)[:120], "sentence_id": s.id, "source": s.source, "page": s.page, "sentence_text": s.text})
    return issues, oks


# ------------------------------------------------------------------ 4) Crossref: correcciones y retractaciones
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>)\]]+)", re.I)


def find_doi(readme: str, first_pages: str):
    for t in (readme, first_pages):
        m = DOI_RE.search(t or "")
        if m:
            return m.group(1).rstrip(".,;")
    return None


def crossref(doi: str, timeout=8):
    import requests
    r = requests.get(f"https://api.crossref.org/works/{doi}", timeout=timeout,
                     headers={"User-Agent": "PaperAudit/1.0 (hackathon; mailto:none@example.com)"})
    r.raise_for_status()
    m = r.json()["message"]
    ups = [{"type": u.get("type", ""), "doi": u.get("DOI", ""), "date": "-".join(map(str, (u.get("updated", {}).get("date-parts") or [[""]])[0]))}
           for u in m.get("updated-by", [])]
    return {"doi": doi, "title": (m.get("title") or [""])[0], "cited_by": m.get("is-referenced-by-count"), "updates": ups}


# ------------------------------------------------------------------ 5) Objetos R (.rda/.rds)
def read_r(path: Path):
    import pyreadr
    res = pyreadr.read_r(str(path))
    return {k: v for k, v in res.items() if isinstance(v, pd.DataFrame)}


def r_object_checks(objs, rel):
    """Recalcula frecuencias de alteración por gen desde un objeto R de alteraciones (genérico: columnas Gene + Sample)."""
    derived, notes = [], []
    for name, df in objs.items():
        cols = {c.lower(): c for c in df.columns}
        gcol, scol = cols.get("gene"), cols.get("sample")
        if gcol and scol and len(df) < 200000:
            genes = df[gcol].astype(str).str.split("@@").str[0]
            per = df.assign(_g=genes).groupby("_g")[scol].nunique().sort_values(ascending=False)
            nsamp = df[scol].nunique()
            top = ", ".join(f"{g} {k}/{nsamp}" for g, k in per.head(8).items())
            notes.append(f"{rel} [{name}]: {len(df)} alteraciones en {nsamp} muestras; genes más alterados: {top}")
            for g, k in per.head(40).items():
                derived.append(Derived(rel, name, f"muestras con alteración en {g} = {k} de {nsamp} ({100*k/nsamp:.1f}%)", float(k)))
                derived.append(Derived(rel, name, f"porcentaje de muestras con {g} = {100*k/nsamp:.1f}%", 100 * k / nsamp))
    return derived, notes


# ------------------------------------------------------------------ 6) Ejecutar el código de los autores (opcional)
def run_code(files, folder: Path, timeout=60):
    """Ejecuta .py / .R de los autores en una copia temporal, sin variables de proxy, con límite de tiempo."""
    results = []
    tmp = Path(tempfile.mkdtemp(prefix="pa_run_"))
    try:
        shutil.copytree(folder, tmp / "work", dirs_exist_ok=True)
        env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower() and not k.endswith("_KEY") and "TOKEN" not in k}
        env["MPLBACKEND"] = "Agg"
        for f in files:
            rel = str(f.relative_to(folder))
            ext = f.suffix.lower()
            cmd = [sys.executable, rel] if ext == ".py" else (["Rscript", rel] if ext == ".r" and shutil.which("Rscript") else None)
            if cmd is None:
                results.append({"file": rel, "status": "no ejecutado", "detail": "no hay intérprete disponible", "stdout": ""})
                continue
            try:
                p = subprocess.run(cmd, cwd=tmp / "work", env=env, capture_output=True, text=True, timeout=timeout)
                results.append({"file": rel, "status": "ok" if p.returncode == 0 else f"error (código {p.returncode})",
                                "detail": (p.stderr or "")[-400:], "stdout": (p.stdout or "")[-4000:]})
            except subprocess.TimeoutExpired:
                results.append({"file": rel, "status": "tiempo agotado", "detail": f">{timeout}s", "stdout": ""})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return results
