"""Indexa los datos del paper: cada número con su celda exacta + valores recalculados."""
import math
import re
from pathlib import Path

import pandas as pd


def _is_text(col):
    return not pd.api.types.is_numeric_dtype(col) and not pd.api.types.is_bool_dtype(col)

from .extract import Cell, Derived, load_tables

FRAC_RE = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*$")


def _fix_header(df: pd.DataFrame):
    """Las hojas de suplementos suelen tener un título arriba. Busca la fila de encabezado real."""
    title = ""
    raw = df
    if raw.shape[0] == 0:
        return raw, title, 1
    width = raw.notna().sum(axis=1)
    maxw = width.max()
    hdr = 0
    for i in range(min(15, len(raw))):
        row = raw.iloc[i]
        nn = row.notna().sum()
        strs = sum(isinstance(v, str) for v in row if pd.notna(v))
        if nn >= max(2, 0.5 * maxw) and strs >= 0.6 * nn:
            hdr = i
            break
    if hdr > 0 or isinstance(raw.iloc[0, 0], str) and raw.iloc[0].notna().sum() == 1:
        if isinstance(raw.iloc[0, 0], str) and raw.iloc[0].notna().sum() == 1:
            title = str(raw.iloc[0, 0])
    cols = []
    for j, v in enumerate(raw.iloc[hdr]):
        name = str(v).strip() if pd.notna(v) else f"col{j+1}"
        while name in cols:
            name += "_"
        cols.append(name)
    body = raw.iloc[hdr + 1:].copy()
    body.columns = cols
    body = body.dropna(how="all")
    body.index = body.index + 1  # índice = fila de Excel/CSV
    for c in body.columns:
        conv = pd.to_numeric(body[c], errors="coerce")
        nn = body[c].notna().sum()
        if nn and conv.notna().sum() >= 0.8 * nn:
            body[c] = conv
    return body, title, hdr + 2  # fila Excel del primer dato


class DataIndex:
    def __init__(self):
        self.cells: list[Cell] = []
        self.derived: list[Derived] = []
        self.tables = []      # (rel, sheet, title, df, first_row)
        self.files = []       # inventario
        self.issues = []      # problemas forenses en los datos
        self.checks_ok = []   # verificaciones que pasaron

    # ---------- carga ----------
    def add_file(self, path: Path, rel: str):
        book = load_tables_raw(path)
        if "__error__" in book:
            self.files.append({"file": rel, "status": "no se pudo leer", "detail": book["__error__"]})
            return
        nrows = 0
        for sheet, raw in book.items():
            df, title, first = _fix_header(raw)
            sheet = "" if sheet in ("", None) or len(book) == 1 and path.suffix.lower() == ".csv" else str(sheet)
            self.tables.append((rel, sheet, title, df, first))
            nrows += len(df)
            self._index(rel, sheet, title, df, first)
        self.files.append({"file": rel, "status": "leído", "detail": f"{len(book)} hoja(s), {nrows} filas"})

    def _index(self, rel, sheet, title, df, first):
        cols = [str(c) for c in df.columns]
        ctx_idx = [j for j, c in enumerate(df.columns) if _is_text(df[c])][:3]
        vals = df.to_numpy(dtype=object)
        idx = list(df.index)
        for r_i, row in enumerate(vals):
            ctx = " ".join(str(row[j]) for j in ctx_idx if row[j] is not None and str(row[j]) != "nan")[:120]
            for j, v in enumerate(row):
                fv = to_float(v)
                if fv is not None:
                    self.cells.append(Cell(rel, sheet, idx[r_i], cols[j], fv, ctx + " " + cols[j]))
                elif isinstance(v, str) and "/" in v:
                    m = FRAC_RE.match(v)
                    if m and int(m.group(2)) > 0:
                        k, n = int(m.group(1)), int(m.group(2))
                        self.cells.append(Cell(rel, sheet, idx[r_i], cols[j], float(k), ctx + " " + cols[j]))
                        self.derived.append(Derived(rel, sheet, f"{k}/{n} en fila {idx[r_i]} '{cols[j]}' = {100*k/n:.1f}%", 100 * k / n))
        self._derive(rel, sheet, title, df, first)
        self._forensics(rel, sheet, df, first)

    def _derive(self, rel, sheet, title, df, first):
        n = len(df)
        if n:
            self.derived.append(Derived(rel, sheet, f"número de filas = {n}", float(n)))
        cols = list(df.columns)
        # pares conteo / total en la misma fila -> porcentaje
        num_cols = [c for c in cols if pd.api.types.is_numeric_dtype(df[c]) and df[c].notna().any()]
        low = {c: str(c).lower() for c in num_cols}
        totals = [c for c in num_cols if re.search(r"(risk|total|n_|^n$|participants|people|chromosomes|patients|samples)", low[c])]
        counts = [c for c in num_cols if re.search(r"(cases|count|events|positive|detected|incident|deaths)", low[c]) and c not in totals]
        for cnt in counts:
            for tot in totals:
                for r_i, (a, b) in enumerate(zip(df[cnt], df[tot])):
                    if pd.notna(a) and pd.notna(b) and b and 0 <= a <= b:
                        self.derived.append(Derived(rel, sheet, f"'{cnt}'/'{tot}' fila {df.index[r_i]} = {a:.0f}/{b:.0f} = {100*a/b:.1f}%", 100 * a / b))
                ta, tb = df[cnt].sum(), df[tot].sum()
                if tb:
                    self.derived.append(Derived(rel, sheet, f"total '{cnt}'/'{tot}' = {ta:.0f}/{tb:.0f} = {100*ta/tb:.1f}%", 100 * ta / tb))
                    self.derived.append(Derived(rel, sheet, f"suma de '{tot}' = {tb:.0f}", float(tb)))
                    self.derived.append(Derived(rel, sheet, f"suma de '{cnt}' = {ta:.0f}", float(ta)))
        # columnas categóricas -> conteos por categoría
        for c in cols:
            if _is_text(df[c]):
                vc = df[c].dropna().astype(str).value_counts()
                if 1 < len(vc) <= 30 and len(df) >= 10:
                    for cat, k in vc.items():
                        self.derived.append(Derived(rel, sheet, f"filas con '{c}' = '{cat}' → {k}", float(k)))
                        self.derived.append(Derived(rel, sheet, f"porcentaje con '{c}' = '{cat}' → {100*k/len(df):.1f}%", 100 * k / len(df)))
        for c in num_cols:
            s = df[c].dropna()
            if len(s) >= 3:
                self.derived.append(Derived(rel, sheet, f"media de '{c}' = {s.mean():.4g}", float(s.mean())))
                self.derived.append(Derived(rel, sheet, f"mediana de '{c}' = {s.median():.4g}", float(s.median())))
                self.derived.append(Derived(rel, sheet, f"suma de '{c}' = {s.sum():.6g}", float(s.sum())))

    # ---------- forense en datos ----------
    def _forensics(self, rel, sheet, df, first):
        where = f"{rel}{' [' + sheet + ']' if sheet else ''}"
        cols = list(df.columns)
        low = {c: str(c).lower() for c in cols}
        # 1) fracción "k/n" vs columna de porcentaje vecina
        for i, c in enumerate(cols):
            if not _is_text(df[c]):
                continue
            fr = df[c].astype(str).str.match(FRAC_RE)
            if fr.sum() < 2:
                continue
            pct_col = next((d for d in cols[i + 1:i + 2] if "pct" in low[d] or "%" in low[d] or "percent" in low[d]), None)
            if not pct_col:
                continue
            bad, good = 0, 0
            for r_i, (fv, pv) in enumerate(zip(df[c], df[pct_col])):
                m = FRAC_RE.match(str(fv))
                p = to_float(pv)
                if not m or p is None or int(m.group(2)) == 0:
                    continue
                calc = 100 * int(m.group(1)) / int(m.group(2))
                if abs(calc - p) > 1.0:
                    bad += 1
                    self.issues.append({"type": "Porcentaje no cuadra", "severity": "alta",
                                        "where": f"{where} fila {df.index[r_i]}, '{c}' y '{pct_col}'",
                                        "detail": f"{fv} = {calc:.1f}% pero la tabla dice {p}%"})
                else:
                    good += 1
            if good:
                self.checks_ok.append(f"{where}: {good} porcentajes recalculados desde '{c}' coinciden con '{pct_col}'")
        # 2) intervalos de confianza: inferior <= estimado <= superior
        lows = [c for c in cols if re.search(r"(lower|ci.?low|_lo\b|lcl)", low[c])]
        for lo in lows:
            key = re.sub(r"(ci95_)?(lower|ci_?low|lo|lcl)_?", "", low[lo]).strip("_")
            up = next((c for c in cols if re.search(r"(upper|ci.?up|_hi\b|ucl)", low[c]) and re.sub(r"(ci95_)?(upper|ci_?up|hi|ucl)_?", "", low[c]).strip("_") == key), None)
            est = next((c for c in cols if c not in (lo, up) and key and (low[c] == key or low[c].endswith("_" + key))
                        and not re.search(r"(lower|upper|ci95|^p_|p.?value)", low[c]) and pd.api.types.is_numeric_dtype(df[c])), None)
            if not up or not est:
                continue
            bad = 0
            for r_i, (e, a, b) in enumerate(zip(df[est], df[lo], df[up])):
                if pd.notna(e) and pd.notna(a) and pd.notna(b) and not (a <= e <= b):
                    bad += 1
                    self.issues.append({"type": "Estimado fuera de su IC", "severity": "alta",
                                        "where": f"{where} fila {df.index[r_i]}", "detail": f"{est}={e} no está entre {a} y {b}"})
            if not bad:
                self.checks_ok.append(f"{where}: '{est}' está dentro de su IC [{lo}, {up}] en todas las filas")
        # 3) p-valores en [0,1]
        for c in cols:
            if re.search(r"(^p$|p.?value|pval)", low[c]) and pd.api.types.is_numeric_dtype(df[c]):
                bad = df[c][(df[c] < 0) | (df[c] > 1)]
                if len(bad):
                    self.issues.append({"type": "p-valor imposible", "severity": "alta", "where": f"{where} '{c}'",
                                        "detail": f"{len(bad)} valores fuera de [0,1]"})
                else:
                    self.checks_ok.append(f"{where}: todos los p-valores de '{c}' están en [0,1]")
        # 4) frecuencias de un grupo que deben sumar 1 (o 100)
        freq = [c for c in cols if "freq" in low[c] and pd.api.types.is_numeric_dtype(df[c])]
        for c in freq:
            s = df[c].dropna()
            if 3 <= len(s) <= 12:
                tot = s.sum()
                target = 100 if tot > 1.5 else 1
                if abs(tot - target) > 0.021 * target:
                    self.issues.append({"type": "Frecuencias no suman 1", "severity": "media", "where": f"{where} '{c}'",
                                        "detail": f"suman {tot:.3f}, deberían sumar {target}"})
                else:
                    self.checks_ok.append(f"{where}: frecuencias de '{c}' suman {tot:.2f} (≈{target}, OK por redondeo)")

    # ---------- búsqueda ----------
    def find(self, value: float, decimals: int, is_pct: bool, words: set):
        """Devuelve celdas/derivados que coinciden con value respetando el redondeo reportado."""
        tol = 0.5 * 10 ** (-decimals) + 1e-9
        targets = [value]
        if is_pct:
            targets.append(value / 100)
        if not is_pct and value <= 1 and decimals >= 2:
            targets.append(value * 100)
        hits = []
        for t in targets:
            tt = tol if t == value else tol / 100 if t < value else tol * 100
            for c in self.cells:
                if abs(c.value - t) <= tt:
                    hits.append(("cell", c, _overlap(words, c.context + " " + c.sheet)))
            for d in self.derived:
                if abs(d.value - t) <= tt:
                    hits.append(("derived", d, _overlap(words, d.what + " " + d.sheet + " " + d.file)))
        hits.sort(key=lambda h: (-h[2], h[0] != "derived"))
        return hits


def load_tables_raw(path: Path):
    ext = path.suffix.lower()
    try:
        if ext in (".csv", ".tsv", ".txt"):
            sep = "," if ext == ".csv" else "\t"
            return {"": pd.read_csv(path, sep=sep, header=None, nrows=6000, low_memory=False)}
        try:
            return pd.read_excel(path, sheet_name=None, header=None, nrows=6000, engine="calamine")
        except Exception:
            return pd.read_excel(path, sheet_name=None, header=None, nrows=6000)
    except Exception as e:
        return {"__error__": str(e)}


def to_float(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return None if (isinstance(v, float) and math.isnan(v)) else float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "")
        if re.fullmatch(r"-?\d+(\.\d+)?", s):
            return float(s)
    return None


def _overlap(words, text):
    t = set(re.findall(r"[a-z0-9]+", str(text).lower()))
    return len(words & t)
