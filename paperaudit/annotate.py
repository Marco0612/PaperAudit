"""Ubica en el PDF (coordenadas exactas) cada afirmación, número, evidencia y problema, para dibujar el paper anotado."""
import re
from pathlib import Path

import pymupdf


def _locate(page, text, max_chunks=14):
    """Encuentra los rectángulos de una oración en la página buscando trozos de ~5 palabras."""
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    rects = []
    for size in (6, 4):
        chunks = [" ".join(words[i:i + size]) for i in range(0, len(words), size)][:max_chunks]
        for ch in chunks:
            if len(ch) < 8:
                continue
            try:
                hits = page.search_for(ch)
            except Exception:
                hits = []
            if len(hits) <= 3:
                rects += hits
        if rects:
            break
    return _merge_lines(rects)


def _merge_lines(rects):
    """Une rectángulos de la misma línea para dibujar un subrayado limpio."""
    rects = sorted(rects, key=lambda r: (round(r.y0), r.x0))
    out = []
    for r in rects:
        if out and abs(out[-1].y0 - r.y0) < 3 and r.x0 - out[-1].x1 < 25:
            out[-1] = out[-1] | r
        elif not any(o.contains(r) for o in out):
            out.append(pymupdf.Rect(r))
    return out


def _cluster(rects):
    """Si una oración se encontró en zonas separadas de la página, conserva el grupo más grande."""
    if len(rects) <= 2:
        return rects
    rects = sorted(rects, key=lambda r: r.y0)
    groups, cur = [], [rects[0]]
    for r in rects[1:]:
        if r.y0 - cur[-1].y1 < 40:
            cur.append(r)
        else:
            groups.append(cur)
            cur = [r]
    groups.append(cur)
    return max(groups, key=len)


def _box(r):
    return [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)]


def build(folder: Path, d: dict):
    folder = Path(folder)
    docs, notes = {}, {}

    def page_of(source, pno):
        if source not in docs:
            p = folder / source
            if not p.exists():
                return None
            docs[source] = pymupdf.open(p)
        doc = docs[source]
        return doc[pno - 1] if 1 <= pno <= len(doc) else None

    def add(source, pno, ann):
        notes.setdefault((source, pno), []).append(ann)

    vcol = {"Verified": "ok", "Contradicted": "bad", "Cannot be assessed": "na"}
    for c in d.get("claims", []):
        pg = page_of(c["source"], c["page"])
        if pg is None:
            continue
        rects = _cluster(_locate(pg, c["claim"]))
        if not rects:
            continue
        add(c["source"], c["page"], {"type": "claim", "tone": vcol[c["verdict"]], "label": c["id"], "ref": c["id"],
                                      "title": f"{c['id']} · {c['verdict_es']}", "text": c["reason"],
                                      "rects": [_box(r) for r in rects]})
        area = rects[0]
        for r in rects[1:]:
            area |= r
        area = area + (-4, -4, 4, 4)
        supported = {e["supports"] for e in c["evidence"]}
        missing = re.search(r"sin evidencia para: ([^.]+)", c["reason"])
        missing = {x.strip() for x in missing.group(1).split(",")} if missing else set()
        bad = set()
        if c["verdict"] == "Contradicted":
            for i in c["issues"]:
                bad |= {x for x in re.findall(r"\d+\.\d+|\d{2,}", i.get("quote", ""))}
        for raw in sorted(supported | missing | bad, key=len, reverse=True):
            if raw in ("contexto", "fe de erratas"):
                continue
            num = raw.replace("%", "").strip()
            tone = "bad" if num in bad else "ok" if raw in supported else "na"
            for r in pg.search_for(num):
                if area.intersects(r):
                    add(c["source"], c["page"], {"type": "num", "tone": tone, "ref": c["id"], "label": "",
                                                  "title": f"{raw} · " + {"ok": "reproducido", "bad": "contradicho", "na": "sin evidencia"}[tone],
                                                  "text": "", "rects": [_box(r)]})
                    break
        for k, e in enumerate(c["evidence"]):
            if "source" not in e:
                continue
            ep = page_of(e["source"], e["page"])
            if ep is None:
                continue
            if e["kind"] == "figure":
                er = [pymupdf.Rect(e["bbox"])] + ([pymupdf.Rect(e["image_bbox"])] if e.get("image_bbox") else [])
                add(e["source"], e["page"], {"type": "evidence", "tone": "fig", "label": c["id"], "ref": c["id"],
                                              "title": f"{e['supports']} citada por {c['id']}", "text": e["quote"][:200],
                                              "rects": [_box(r) for r in er]})
                continue
            if e["kind"] == "table":
                hits = ep.search_for(e["supports"].replace("%", "").strip())
                er = hits[:1]
            else:
                er = _cluster(_locate(ep, e["quote"]))
            if er:
                add(e["source"], e["page"], {"type": "evidence", "tone": "corr" if e["kind"] == "correction" else "ev",
                                              "label": c["id"], "ref": c["id"],
                                              "title": f"Evidencia de {c['id']}" + ("" if e["supports"] == "contexto" else f" · respalda {e['supports']}"),
                                              "text": e["loc"], "rects": [_box(r) for r in er]})
    for p in d.get("reporting_gaps", {}).get("documented_problems", []):
        src, pno, txt = p.get("source"), p.get("page"), p.get("sentence_text")
        if not (src and pno and txt):
            continue
        pg = page_of(src, pno)
        if pg is None:
            continue
        rects = _cluster(_locate(pg, txt))
        if rects:
            add(src, pno, {"type": "issue", "tone": "bad", "label": "!", "ref": "issues", "title": p["type"],
                           "text": p["detail"], "rects": [_box(r) for r in rects]})
    out = []
    for source in [d.get("main_pdf", "paper.pdf")] + sorted({s for s, _ in notes} - {d.get("main_pdf", "paper.pdf")}):
        if page_of(source, 1) is None:
            continue
        doc = docs[source]
        pages = []
        for i, pg in enumerate(doc, start=1):
            pages.append({"n": i, "w": round(pg.rect.width, 1), "h": round(pg.rect.height, 1), "annots": notes.get((source, i), [])})
        out.append({"source": source, "pages": pages})
    return out


def render_png(folder: Path, source: str, pno: int, zoom=1.7):
    doc = pymupdf.open(Path(folder) / source)
    pix = doc[pno - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return pix.tobytes("png")


TONE_RGB = {"ok": (0.18, 0.49, 0.31), "bad": (0.70, 0.15, 0.12), "na": (0.45, 0.47, 0.50),
            "ev": (1.0, 0.85, 0.30), "corr": (0.95, 0.65, 0.35), "fig": (0.36, 0.48, 0.84)}


def export_pdfs(folder: Path, annotated, out_dir: Path):
    """Escribe copias de los PDFs con anotaciones nativas (subrayado, resaltado, recuadros y notas)."""
    written = []
    for src in annotated:
        if not any(p["annots"] for p in src["pages"]):
            continue
        doc = pymupdf.open(Path(folder) / src["source"])
        for p in src["pages"]:
            page = doc[p["n"] - 1]
            for a in p["annots"]:
                rects = [pymupdf.Rect(r) for r in a["rects"]]
                col = TONE_RGB.get(a["tone"], (1, 0.85, 0.3))
                try:
                    if a["type"] == "claim":
                        an = page.add_underline_annot(rects)
                    elif a["type"] == "evidence":
                        an = page.add_highlight_annot(rects)
                    else:
                        r = rects[0]
                        for x in rects[1:]:
                            r |= x
                        an = page.add_rect_annot(r + (-1.5, -1.5, 1.5, 1.5))
                    an.set_colors(stroke=col)
                    an.set_info(title=f"PaperAudit · {a['label'] or a['type']}", content=f"{a['title']}\n{a['text']}".strip())
                    an.update()
                except Exception:
                    continue
                if a["label"] and a["type"] in ("claim", "issue"):
                    r0 = rects[0]
                    try:
                        note = page.add_text_annot((4 if r0.x0 < page.rect.width / 2 else page.rect.width - 22, r0.y0), f"{a['title']}\n{a['text']}"[:1500], icon="Comment")
                        note.set_colors(stroke=col)
                        note.set_info(title=f"PaperAudit · {a['label']}")
                        note.update()
                    except Exception:
                        pass
        name = "paper_anotado.pdf" if src["source"] == "paper.pdf" else "anotado_" + src["source"].replace("/", "_")
        out = Path(out_dir) / name
        doc.save(out, garbage=3, deflate=True)
        written.append(str(out))
    return written
