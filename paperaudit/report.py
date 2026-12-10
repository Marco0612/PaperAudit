"""Salidas: dossier en Markdown/JSON/HTML, árbol de evidencia y resumen de la colección."""
import html
import json
import re
from collections import defaultdict

ICON = {"Verified": "✅", "Contradicted": "❌", "Cannot be assessed": "⚪"}
COLOR = {"Verified": "#1f9d55", "Contradicted": "#d64545", "Cannot be assessed": "#8a8f98"}
KIND_ES = {"figure": "figura del paper", "table": "tabla del PDF", "data": "dato", "recalculated": "recálculo", "paper": "paper", "supplement": "suplemento",
           "passage": "pasaje", "correction": "fe de erratas"}


# ---------------------------------------------------------------- Markdown
def to_markdown(d):
    L = [f"# Dossier de revisión — {d['title']}", f"`{d['paper_id']}`  ·  generado por PaperAudit en {d['run']['seconds']} s, costo ${d['run']['cost_usd']:.2f}\n"]
    L += ["## 1. Resumen (≤150 palabras)", d["summary"] or "_No se detectó resumen._", ""]
    L += ["## 2. Claims principales"]
    for c in d["claims"]:
        L.append(f"{c['id'][1:]}. {c['claim']}  \n   _Fuente: {d['paper_id']} · {c['loc']}_")
    L += ["", "## 3. Chequeo de evidencia", "| # | Veredicto | Confianza | Razón |", "|---|---|---|---|"]
    for c in d["claims"]:
        L.append(f"| {c['id']} | {ICON[c['verdict']]} {c['verdict']} | {c['confidence']} | {c['reason'].replace('|', '/')} |")
    L.append("")
    for c in d["claims"]:
        L.append(f"**{c['id']} — {c['verdict']}**")
        for e in c["evidence"]:
            L.append(f"- [{KIND_ES.get(e['kind'], e['kind'])}] `{d['paper_id']}/{e['loc']}` — “{e['quote'][:220]}” (respalda: {e['supports']})")
        if not c["evidence"]:
            L.append("- Sin evidencia localizable.")
        L.append("")
    dc = d["data_code_check"]
    L += ["## 4. Chequeo de datos y código", "**Archivos:**"]
    L += [f"- `{f['file']}`: {f['status']} ({f['detail']})" for f in dc["files"]] or ["- Ninguno"]
    L += ["", "**Verificado:**"] + [f"- {x}" for x in dc["verified"]] or []
    L += ["", "**Falló:**"] + ([f"- {x}" for x in dc["failed"]] or ["- Nada falló."])
    L += ["", "**No se pudo ejecutar / evaluar:**"] + ([f"- {x}" for x in dc["not_run"]] or ["- —"])
    if dc.get("reanalysis"):
        L += ["", "**Re-análisis desde los datos:**"] + [f"- {x}" for x in dc["reanalysis"]]
    if d.get("figures"):
        L += ["", "**Figuras y tablas del paper:** " + "; ".join(f"{f['label']} (p.{f['page']}, citada {f['cited']} vez/veces{', paneles ' + ''.join(f['panels']) if f['panels'] else ''})" for f in d["figures"])]
    if dc.get("pdf_tables"):
        L += ["", f"**Tablas leídas del PDF como celdas:** {len(dc['pdf_tables'])} ({'; '.join(t['where'] for t in dc['pdf_tables'])})"]
    g = d["reporting_gaps"]
    L += ["", "## 5. Vacíos de reporte", "**Problemas documentados**"]
    L += [f"- **{p['type']}** ({p['severity']}) — {d['paper_id']}/{p['where']}: {p['detail']}" for p in g["documented_problems"]] or ["- Ninguno detectado."]
    L += ["", "**Información faltante**"] + ([f"- {m}" for m in g["missing_information"]] or ["- —"])
    L += ["", "## 6. Preguntas para los autores"] + [f"{i}. {q}" for i, q in enumerate(d["questions"], 1)]
    r = d["recommendation"]
    L += ["", "## 7. Recomendación", f"**{r['decision']}** — confianza **{r['confidence']}**. {r['reason']}", ""]
    if d["datasets"]:
        L += ["## Datos y repositorios citados en el paper"]
        L += [f"- {x['kind']}: **{x['id']}** {('— ' + x['url']) if x['url'] else ''} (mencionado en {x['where']}){' · ' + x['online'] if x.get('online') else ''}" for x in d["datasets"]]
        L.append("")
    cr = d.get("crossref")
    if cr:
        L += ["## Registro en Crossref", f"doi:{cr['doi']}" + (f" — sin conexión ({cr['error']})" if cr.get("error") else "")]
        L += [f"- {u['type']} del {u['date']}: https://doi.org/{u['doi']}" for u in cr.get("updates", [])] or ["- Sin correcciones ni retractaciones registradas."]
        L.append("")
    gd = d["citation_guard"]
    L += ["## Guardia de citas", f"{gd['kept']}/{gd['checked']} citas comprobadas literalmente en su fuente; {gd['dropped']} eliminadas.", ""]
    return "\n".join(L)


# ---------------------------------------------------------------- Árbol de evidencia
def graph(d):
    nodes, edges, seen = [], [], set()
    def add(nid, **kw):
        if nid not in seen:
            seen.add(nid)
            nodes.append({"id": nid, **kw})
    add("paper", label=_wrap(d["title"][:70]), shape="box", color="#1d3557", font={"color": "white"}, level=0,
        title=d["paper_id"])
    for c in d["claims"]:
        add(c["id"], label=f"{c['id']} {ICON[c['verdict']]}\n" + _wrap(c["claim"][:80]), shape="box",
            color=COLOR[c["verdict"]], font={"color": "white"}, level=1, title=f"{c['verdict']}: {c['reason']}", claim=c["id"])
        edges.append({"from": "paper", "to": c["id"]})
        for e in c["evidence"]:
            key = re.sub(r"(fila \d+).*", r"\1", e["loc"]) if e["kind"] in ("data",) else e["loc"]
            nid = f"E::{key}"
            col = {"data": "#2a9d8f", "recalculated": "#e9c46a", "paper": "#457b9d", "supplement": "#6d597a",
                   "passage": "#a8dadc", "correction": "#f4a261"}.get(e["kind"], "#ccc")
            add(nid, label=_wrap(key, 28), shape="ellipse", color=col, level=2,
                title=f"[{KIND_ES.get(e['kind'], e['kind'])}] {e['quote'][:200]}", ev=e)
            edges.append({"from": c["id"], "to": nid, "label": e["supports"][:12]})
        for i, iss in enumerate(c["issues"]):
            nid = f"I::{iss['type']}::{iss['where']}"
            add(nid, label="⚠ " + _wrap(iss["type"], 24), shape="box", color="#d64545", font={"color": "white"}, level=2,
                title=iss["detail"])
            edges.append({"from": c["id"], "to": nid, "color": "#d64545"})
    for p in d["reporting_gaps"]["documented_problems"]:
        nid = f"I::{p['type']}::{p['where']}"
        if nid not in seen:
            add(nid, label="⚠ " + _wrap(p["type"], 24), shape="box", font={"color": "white"}, color="#f4a261" if p["severity"] != "alta" else "#d64545",
                level=1, title=f"{p['where']}: {p['detail']}")
            edges.append({"from": "paper", "to": nid, "dashes": True})
    for x in d["datasets"][:8]:
        nid = f"D::{x['id']}"
        add(nid, label="🗄 " + x["id"], shape="box", color="#e0e7ff", level=1, title=f"{x['kind']} {x['url']}")
        edges.append({"from": "paper", "to": nid, "dashes": True})
    return {"nodes": nodes, "edges": edges}


from pathlib import Path as _P
_VIS = (_P(__file__).parent / "assets" / "vis-network.min.js").read_text(encoding="utf-8").replace("</script", "<\\/script")


def graph_html(g, height=620, hierarchical=True):
    opts = {
        "layout": {"hierarchical": {"enabled": hierarchical, "direction": "LR", "sortMethod": "directed",
                                     "levelSeparation": 330, "nodeSpacing": 70}},
        "physics": {"enabled": not hierarchical},
        "nodes": {"font": {"size": 13, "face": "Inter, Arial"}, "margin": 8, "widthConstraint": {"maximum": 260}},
        "edges": {"arrows": "to", "smooth": {"type": "cubicBezier"}, "font": {"size": 10, "align": "middle"}, "color": "#9aa5b1"},
        "interaction": {"hover": True, "tooltipDelay": 80},
    }
    gjson = json.dumps(g).replace("</", "<\\/")
    ojson = json.dumps(opts)
    return f"""<div id="g" style="height:{height}px;border:1px solid #e5e7eb;border-radius:12px;background:#fff"></div>
<script>{_VIS}</script>
<script>
const data = {gjson};
data.nodes.forEach(n => {{ if (n.title) {{ const el = document.createElement('div'); el.style.maxWidth='420px'; el.style.whiteSpace='normal'; el.innerText = n.title; n.title = el; }} }});
new vis.Network(document.getElementById('g'), {{nodes: new vis.DataSet(data.nodes), edges: new vis.DataSet(data.edges)}}, {ojson});
</script>"""


def to_html(d):
    import markdown as md_lib  # opcional
    body = md_lib.markdown(to_markdown(d), extensions=["tables"])
    return _page(d["title"], f"<h2>Árbol de evidencia</h2><p>Pasa el mouse por cada nodo para ver la cita exacta.</p>{graph_html(graph(d))}{body}")


def to_html_safe(d):
    try:
        return to_html(d)
    except ImportError:
        body = "<pre>" + html.escape(to_markdown(d)) + "</pre>"
        return _page(d["title"], f"<h2>Árbol de evidencia</h2>{graph_html(graph(d))}{body}")


def _page(title, inner):
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{font-family:Inter,Arial,sans-serif;max-width:1150px;margin:32px auto;padding:0 20px;color:#1f2937;line-height:1.5}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #e5e7eb;padding:6px 8px;vertical-align:top;font-size:14px}}
th{{background:#f3f4f6}}code{{background:#f3f4f6;padding:1px 4px;border-radius:4px;font-size:12px}}h1{{color:#1d3557}}</style></head>
<body>{inner}</body></html>"""


def _wrap(s, n=34):
    words, lines, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) > n:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    return "\n".join(lines[:4])


# ---------------------------------------------------------------- Colección
GENERIC = set("USA DNA RNA PCR SNP SNPS SD SE CI OR HR AUC ROC NIH FDA AND THE FOR WITH NOT ARE MRI CSF PBS USD "
              "FIG TABLE NEJM PNAS ASA SDS BMI LDL HDL WHO ICD III TCA".split())


def collection_summary(dossiers):
    ents = defaultdict(set)
    claim_by_ent = defaultdict(list)
    for d in dossiers:
        text = " ".join(c["claim"] for c in d["claims"]) + " " + d["summary"] + " " + d["title"]
        found = set(re.findall(r"\b[A-Z][A-Z0-9]{2,7}\b", text)) - GENERIC
        found |= {w.title() for w in re.findall(r"\b(alzheimer|diabetes|glioblastoma|cancer|amyloid|apolipoprotein|tumou?r|neuron)\w*", text, re.I)}
        for e in found:
            ents[e].add(d["paper_id"])
            for c in d["claims"]:
                if e.lower() in c["claim"].lower():
                    claim_by_ent[e].append((d["paper_id"], c))
    shared = {e: sorted(p) for e, p in ents.items() if len(p) >= 2}
    ds = defaultdict(set)
    for d in dossiers:
        for x in d["datasets"]:
            ds[x["id"]].add(d["paper_id"])
    shared_ds = {k: sorted(v) for k, v in ds.items() if len(v) >= 2}
    L = ["# Resumen de la colección", ""]
    L += ["| Paper | Verificados | Contradichos | No evaluables | Problemas | Recomendación | Tiempo |", "|---|---|---|---|---|---|---|"]
    for d in dossiers:
        cs = d["claims"]
        L.append(f"| {d['paper_id']} | {sum(c['verdict']=='Verified' for c in cs)} | {sum(c['verdict']=='Contradicted' for c in cs)} | "
                 f"{sum(c['verdict']=='Cannot be assessed' for c in cs)} | {len(d['reporting_gaps']['documented_problems'])} | "
                 f"{d['recommendation']['decision']} ({d['recommendation']['confidence']}) | {d['run']['seconds']} s |")
    L += ["", "## Temas y entidades compartidas entre papers"]
    if shared:
        for e, ps in sorted(shared.items(), key=lambda x: -len(x[1])):
            L.append(f"- **{e}**: {', '.join(ps)}")
    else:
        L.append("- No se encontraron entidades compartidas.")
    L += ["", "## Estudios que comparten datos o cohortes"]
    L += [f"- **{k}** aparece en: {', '.join(v)}" for k, v in shared_ds.items()] or ["- Ningún paper comparte un dataset o accesión identificable con otro."]
    L += ["", "## Hallazgos a contrastar (posibles conflictos)"]
    n = 0
    for e, items in claim_by_ent.items():
        papers = {p for p, _ in items}
        if len(papers) >= 2:
            n += 1
            L.append(f"- **{e}**:")
            for p, c in items[:4]:
                L.append(f"  - `{p}` {c['id']} ({c['verdict']}): “{c['claim'][:160]}”")
    if not n:
        L.append("- No hay claims de distintos papers sobre la misma entidad; no se detectan conflictos directos.")
    L += ["", "## Evidencia adicional necesaria"]
    for d in dossiers:
        cba = [c["id"] for c in d["claims"] if c["verdict"] == "Cannot be assessed"]
        miss = d["reporting_gaps"]["missing_information"]
        if cba or miss:
            L.append(f"- **{d['paper_id']}**: {len(cba)} claims no evaluables ({', '.join(cba) or '—'}). {miss[0] if miss else ''}")
    tot = sum(d["run"]["seconds"] for d in dossiers)
    L += ["", f"_Colección de {len(dossiers)} papers revisada en {tot:.1f} s, costo total $0.00, 0 llamadas a LLM._"]
    return "\n".join(L)
