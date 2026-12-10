"""Figuras y tablas: índice de leyendas, referencias cruzadas y enlace de las afirmaciones con las figuras que citan."""
import re

import pymupdf

CAP_RE = re.compile(r"^\s*(Fig(?:ure)?\.?|FIG(?:URE)?\.?|Table|TABLE|Extended Data Fig\.?)\s*(S?\d+)\s*[.:|]?", re.I)
REF_RE = re.compile(r"\b(Fig(?:ure)?s?\.?|Tables?)\s*(S?\d+)([A-Ha-h](?:\s*(?:,|and|-|–)\s*[A-Ha-h])*)?(?![\w])")
NOT_MAIN = re.compile(r"(supplement\w*|extended data|appendix|ref\.?|reference)\s*$", re.I)


def _kind(word):
    return "Tabla" if word.lower().startswith("tab") else "Figura"


def index(pdf_path, source, sentences):
    """Devuelve {('Figura','2'): {...}} con leyenda, página, rectángulo del bloque y paneles mencionados."""
    figs = {}
    try:
        doc = pymupdf.open(pdf_path)
    except Exception:
        return figs
    for pno, page in enumerate(doc, start=1):
        for b in page.get_text("blocks"):
            txt = " ".join(b[4].split())
            m = CAP_RE.match(txt)
            if not m or len(txt) < 25:
                continue
            key = (_kind(m.group(1)), m.group(2).upper())
            if key in figs:
                continue
            panels = sorted(set(re.findall(r"\(([A-H])\)", txt)) | set(re.findall(r"(?:^|[.;]\s)([A-H])[,.)]\s", txt)))
            img = None
            if key[0] == "Figura":
                rects = []
                for info in page.get_images(full=True):
                    try:
                        rects += page.get_image_rects(info[0])
                    except Exception:
                        pass
                cap_y = b[1]
                above = [r for r in rects if r.y1 <= cap_y + 5 and r.width > 80 and r.height > 60]
                if above:
                    img = max(above, key=lambda r: r.y1)
            figs[key] = {"label": f"{key[0]} {key[1]}", "page": pno, "source": source, "caption": txt[:600],
                         "bbox": [round(x, 1) for x in b[:4]], "image_bbox": [round(x, 1) for x in img] if img else None,
                         "panels": panels, "cited": 0}
    return figs


def crossref(figs, sentences, main_source):
    """Revisa referencias en el texto: figuras citadas que no existen, paneles inexistentes y figuras nunca citadas."""
    issues, oks, cites = [], [], {}
    for s in sentences:
        if s.source != main_source or s.label:
            continue
        for m in REF_RE.finditer(s.text):
            before = s.text[max(0, m.start() - 26):m.start()]
            after = s.text[m.end():m.end() + 30]
            if NOT_MAIN.search(before) or re.match(r"\s*(of|in) (the )?(supplement|appendix|ref)", after, re.I):
                continue
            key = (_kind(m.group(1)), m.group(2).upper())
            cites.setdefault(key, []).append(s)
            if key in figs:
                figs[key]["cited"] += 1
                pan = re.findall(r"[A-Za-z]", m.group(3) or "")
                if figs[key]["panels"] and pan:
                    bad = [p.upper() for p in pan if p.upper() not in figs[key]["panels"] and len(p) == 1]
                    if bad and len(figs[key]["panels"]) >= 2:
                        issues.append({"type": "Panel de figura citado que no aparece en su leyenda", "severity": "media",
                                       "where": s.loc(), "detail": f"El texto cita {figs[key]['label']}{''.join(bad)}, pero la leyenda solo describe los paneles {', '.join(figs[key]['panels'])}.",
                                       "quote": m.group(0), "sentence_id": s.id, "source": s.source, "page": s.page, "sentence_text": s.text})
    missing = []
    for key, ss in cites.items():
        if key not in figs and not key[1].startswith("S"):
            missing.append(f"El texto cita {key[0]} {key[1]} (p. {ss[0].page}), pero no se encontró su leyenda en el PDF: puede estar como imagen o en un suplemento no incluido.")
    never = [f["label"] for k, f in figs.items() if f["cited"] == 0 and not k[1].startswith("S")]
    if figs:
        oks.append(f"{len(figs)} figuras/tablas indexadas con su leyenda y página; {sum(1 for f in figs.values() if f['cited'])} citadas en el texto"
                   + (f"; nunca citadas: {', '.join(never)}" if never else ""))
    return issues, oks, missing


def claim_figures(claim_text, figs):
    out = []
    for m in REF_RE.finditer(claim_text):
        if NOT_MAIN.search(claim_text[max(0, m.start() - 26):m.start()]):
            continue
        key = (_kind(m.group(1)), m.group(2).upper())
        if key in figs and key not in [x[0] for x in out]:
            out.append((key, figs[key]))
    return out
