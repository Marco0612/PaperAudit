"""Detectores forenses sobre el texto del paper (estilo statcheck/GRIM, sin LLM)."""
import math
import re

from scipy import stats

NUM = r"(-?\d+(?:\.\d+)?)"
PM = re.compile(r"(\d*\.?\d+)\s*(?:±|\+/-|\+-|t)\s*(\d*\.?\d+)")
Z_RE = re.compile(r"\b[Zz]\s*=\s*" + NUM)
P_RE = re.compile(r"\b[Pp]\s*(=|<|>|≤)\s*(\d*\.?\d+(?:\s*[x×]\s*10\s*-\s*\d+)?)")
T_RE = re.compile(r"\bt\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*" + NUM)
F_RE = re.compile(r"\bF\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*=\s*" + NUM)
CHI_RE = re.compile(r"(?:χ2|χ²|chi-?square[d]?|X2)\s*(?:\(\s*(\d+)\s*\))?\s*=\s*" + NUM, re.I)
FRAC_PCT = re.compile(r"\b(\d+)\s*(?:of|/|out of)\s*(\d+)\s*(?:\w+\s){0,3}?\(\s*(\d+(?:\.\d+)?)\s*%\s*\)")
CI_RE = re.compile(NUM + r"\s*\(?\s*(?:;|,)?\s*95\s*%\s*(?:CI|confidence interval)\s*[,:=]?\s*" + NUM + r"\s*(?:to|-|,)\s*" + NUM, re.I)


def _p(s):
    s = s.replace(" ", "")
    m = re.match(r"(\d*\.?\d+)[x×]10-(\d+)", s)
    return float(m.group(1)) * 10 ** -int(m.group(2)) if m else float(s)


def _dec(x):
    x = x.replace(" ", "")
    return len(x.split(".")[1]) if "." in x and "x" not in x and "×" not in x else 0


def _p_consistent(op, rep, calc, rep_str):
    dec = len(rep_str.split(".")[1]) if "." in rep_str else 0
    if op in ("<", "≤"):
        return calc < rep + 1e-12
    if op == ">":
        return calc > rep
    tol = 0.5 * 10 ** (-dec) if dec else 0.5
    return abs(calc - rep) <= tol + 1e-12


def scan(sentences):
    issues, oks = [], []
    for s in sentences:
        t = s.text
        # --- 1) k de n (p%) ---
        for m in FRAC_PCT.finditer(t):
            k, n, p = int(m.group(1)), int(m.group(2)), float(m.group(3))
            if n == 0 or k > n:
                continue
            calc = 100 * k / n
            dec = len(m.group(3).split(".")[1]) if "." in m.group(3) else 0
            if abs(calc - p) > 0.5 * 10 ** -dec + 0.05:
                issues.append(_iss("Porcentaje no cuadra con su conteo", "alta", s, m.group(0),
                                   f"{k}/{n} = {calc:.2f}% pero el texto dice {p}%"))
            else:
                oks.append((s, f"{k}/{n} = {calc:.1f}% coincide con {p}% reportado"))
        # --- 2) estimado dentro de su IC 95% ---
        for m in CI_RE.finditer(t):
            e, a, b = float(m.group(1)), float(m.group(2)), float(m.group(3))
            if a > b:
                a, b = b, a
            if not (a <= e <= b):
                issues.append(_iss("Estimado fuera de su intervalo de confianza", "alta", s, m.group(0),
                                   f"{e} no está entre {a} y {b}"))
            else:
                oks.append((s, f"{e} está dentro de su IC 95% [{a}, {b}]"))
        # --- 3) statcheck: estadístico vs p reportado ---
        pm = P_RE.search(t)
        calc, label = None, None
        z = Z_RE.search(t)
        tt = T_RE.search(t)
        ff = F_RE.search(t)
        ch = CHI_RE.search(t)
        fn, sv = None, None
        if tt:
            df_ = float(tt.group(1)); sv = tt.group(2)
            fn, label = (lambda x: 2 * stats.t.sf(abs(x), df_)), f"t({tt.group(1)}) = {tt.group(2)}"
        elif ff:
            d1, d2 = int(ff.group(1)), int(ff.group(2)); sv = ff.group(3)
            fn, label = (lambda x: stats.f.sf(x, d1, d2)), f"F({d1},{d2}) = {sv}"
        elif ch and ch.group(1):
            d1 = int(ch.group(1)); sv = ch.group(2)
            fn, label = (lambda x: stats.chi2.sf(x, d1)), f"χ²({d1}) = {sv}"
        elif z:
            sv = z.group(1)
            fn, label = (lambda x: 2 * stats.norm.sf(abs(x))), f"Z = {sv}"
        if fn:
            v = abs(float(sv)); half = 0.5 * 10 ** -(len(sv.split(".")[1]) if "." in sv else 0)
            calc = fn(v)
            prange = sorted([fn(v - half), fn(v + half)])
        if calc is not None and pm:
            try:
                rep = _p(pm.group(2))
                if any(_p_consistent(pm.group(1), rep, x, pm.group(2).replace(" ", "")) for x in (calc, *prange)) or \
                        (pm.group(1) == "=" and prange[0] - 1e-12 <= rep <= prange[1] + 0.5 * 10 ** -_dec(pm.group(2))):
                    oks.append((s, f"{label} → p = {calc:.3g}, consistente con P {pm.group(1)} {pm.group(2)}"))
                else:
                    sev = "alta" if (calc < 0.05) != (rep < 0.05 if pm.group(1) == "=" else pm.group(1) in "<≤") else "media"
                    issues.append(_iss("p-valor inconsistente con su estadístico (statcheck)", sev, s,
                                       f"{label}, P {pm.group(1)} {pm.group(2)}",
                                       f"Recalculado: p = {calc:.3g} (dos colas)"))
            except ValueError:
                pass
        # --- 4) Z recalculado desde dos valores 'a ± s' ---
        pms = PM.findall(t)
        if z and len(pms) >= 2:
            (a, sa), (b, sb) = [(float(x), float(y)) for x, y in pms[:2]]
            if sa > 0 and sb > 0 and a <= 1 and b <= 1:
                zc = abs(a - b) / math.sqrt(sa ** 2 + sb ** 2)
                zr = abs(float(z.group(1)))
                if abs(zc - zr) / max(zr, 1e-9) > 0.25:
                    pc = 2 * stats.norm.sf(zc)
                    issues.append(_iss("Estadístico Z no coincide con los valores reportados", "alta", s,
                                       f"{a} ± {sa} vs {b} ± {sb}, Z = {z.group(1)}",
                                       f"Con esos valores Z = |{a}-{b}|/√({sa}²+{sb}²) = {zc:.2f} (p ≈ {pc:.1g}), "
                                       f"no {zr}. La conclusión (significativo) se mantiene, pero el estadístico reportado no se puede reproducir."))
                else:
                    oks.append((s, f"Z recalculado {zc:.2f} ≈ {zr} reportado"))
    seen, uniq = set(), []
    for i in issues:
        k = (i["type"], i["detail"])
        if k not in seen:
            seen.add(k); uniq.append(i)
    return uniq, oks


def _iss(kind, sev, s, quote, detail):
    return {"type": kind, "severity": sev, "where": s.loc(), "quote": quote, "detail": detail,
            "sentence_id": s.id, "source": s.source, "page": s.page, "sentence_text": s.text}


# ---------- datasets y repositorios citados ----------
ACCESSION_PATTERNS = {
    "GEO": (r"\bGSE\d{3,}\b", "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={}"),
    "SRA/BioProject": (r"\b(?:PRJNA\d+|SRP\d{5,}|SRR\d{5,})\b", "https://www.ncbi.nlm.nih.gov/search/all/?term={}"),
    "Synapse": (r"\bsyn\d{6,}\b", "https://www.synapse.org/#!Synapse:{}"),
    "dbGaP": (r"\bphs\d{6}(?:\.v\d+\.p\d+)?\b", "https://www.ncbi.nlm.nih.gov/projects/gap/cgi-bin/study.cgi?study_id={}"),
    "EGA": (r"\bEGA[SD]\d{8,}\b", "https://ega-archive.org/search/{}"),
    "ArrayExpress": (r"\bE-[A-Z]{4}-\d+\b", "https://www.ebi.ac.uk/biostudies/arrayexpress/studies/{}"),
    "PDB": (r"\bPDB(?: ID| code)?:?\s*([0-9][A-Za-z0-9]{3})\b", "https://www.rcsb.org/structure/{}"),
    "Zenodo/Figshare/Dryad DOI": (r"\b10\.(?:5281/zenodo|6084/m9\.figshare|5061/dryad)\.[\w.]+", "https://doi.org/{}"),
    "GitHub": (r"github\.com/[\w.-]+/[\w.-]+", "https://{}"),
}
NAMED_RESOURCES = ["ROSMAP", "AMP-AD", "TCGA", "Framingham", "UK Biobank", "dbSNP", "COSMIC", "gnomAD",
                   "Bioconductor", "CRAN", "GTEx", "ENCODE", "1000 Genomes", "HapMap", "ADNI", "NHANES"]


def find_datasets(texts):
    """texts: lista de (loc, texto). Devuelve accesos a datos citados en el paper."""
    found, seen = [], set()
    for loc, t in texts:
        for kind, (pat, url) in ACCESSION_PATTERNS.items():
            for m in re.finditer(pat, t):
                acc = m.group(1) if m.groups() else m.group(0)
                acc = acc.rstrip(".")
                if acc not in seen:
                    seen.add(acc)
                    found.append({"kind": kind, "id": acc, "url": url.format(acc), "where": loc})
        for name in NAMED_RESOURCES:
            if re.search(r"\b" + re.escape(name) + r"\b", t) and name not in seen:
                seen.add(name)
                found.append({"kind": "Recurso nombrado", "id": name, "url": "", "where": loc})
    return found


def check_online(datasets, timeout=6):
    """Opcional (--online): comprueba que cada enlace de datos responda."""
    try:
        import requests
    except ImportError:
        return
    for d in datasets:
        if not d["url"]:
            continue
        try:
            r = requests.get(d["url"], timeout=timeout, allow_redirects=True, stream=True)
            d["online"] = f"HTTP {r.status_code}"
        except Exception as e:
            d["online"] = f"sin respuesta ({type(e).__name__})"
