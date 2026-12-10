"""Orquestador: revisa una carpeta de paper y produce el dossier con evidencia trazable."""
import json
import py_compile
import re
import time
from pathlib import Path

from rank_bm25 import BM25Okapi

from . import advanced, figures, forensics
from .data_index import DataIndex
from .extract import CODE_EXT, DATA_EXT, read_pdf, norm

CUES = re.compile(
    r"\b(we (show|find|found|demonstrate|identif|observ|report|conclude)\w*|results? (show|indicate|suggest|demonstrate)\w*|"
    r"significant\w*|associat\w*|increas\w*|decreas\w*|reduc\w*|improv\w*|predict\w*|detect\w*|sensitiv\w*|specific\w*|"
    r"identif\w*|reveal\w*|higher|lower|risk|odds|accura\w*|frequen\w*|mutat\w*|express\w*|outperform\w*)\b", re.I)
NUMTOK = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?![A-Za-z\d])(\s*%)?")
CITE_PAREN = re.compile(r"\(\s*\d+(?:\s*[-,]\s*\d+)*\s*\)")
STOP = set("the a an of and or in on to for with by is are was were be been this that we our from as at it its not "
           "than these those which who has have had into between among per all also more most less".split())
BOILER = re.compile(r"(Universit|Institut|Department|Hospital|Center for|Centre|School of|\bUSA\b|@|e-mail|"
                    r"Correspond|et al\.,|Science \d+|Copyright|©|doi\.org|Received|Accepted|Published online|"
                    r"\b\d{5}\b|Medical Center|Foundation|Vol\. \d+)", re.I)
VERDICT_ES = {"Verified": "Verificado", "Contradicted": "Contradicho", "Cannot be assessed": "No evaluable"}


def tok(s):
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 2]


def numbers_in(text):
    out = []
    for m in NUMTOK.finditer(text):
        raw = m.group(1).replace(",", "")
        v = float(raw)
        pct = bool(m.group(2))
        dec = len(raw.split(".")[1]) if "." in raw else 0
        if not pct and dec == 0 and (v <= 10 or 1900 <= v <= 2035):   # números triviales o años
            continue
        out.append({"raw": m.group(0).strip(), "value": v, "dec": dec, "pct": pct})
    return out


class PaperAudit:
    def __init__(self, folder: Path, online=False, run_code=False):
        self.folder = Path(folder)
        self.online = online
        self.run_code = run_code
        self.paper_id = self.folder.name
        self.t0 = time.time()

    # -------------------------------------------------------------- carga
    def load(self):
        f = self.folder
        pdfs = sorted(f.glob("*.pdf"))
        main = f / "paper.pdf" if (f / "paper.pdf").exists() else (pdfs[0] if pdfs else None)
        if main is None:
            raise FileNotFoundError(f"No hay PDF en {f}")
        self.main_name = main.name
        self.paper = read_pdf(main, main.name)
        self.docs = {main.name: self.paper}
        sid = len(self.paper.sentences)
        self.supp_docs = []
        for p in sorted(f.rglob("*.pdf")):
            if p == main:
                continue
            rel = str(p.relative_to(f))
            d = read_pdf(p, rel, start_id=sid)
            sid += len(d.sentences)
            self.docs[rel] = d
            self.supp_docs.append(d)
        self.all_sents = [s for d in self.docs.values() for s in d.sentences]
        self.data = DataIndex()
        self.code_files, self.other_files = [], []
        for p in sorted(f.rglob("*")):
            if not p.is_file() or p.suffix.lower() == ".pdf" or p.name.startswith("."):
                continue
            rel = str(p.relative_to(f))
            ext = p.suffix.lower()
            if ext in DATA_EXT and p.name.lower() != "readme.txt":
                self.data.add_file(p, rel)
            elif ext in CODE_EXT:
                self.code_files.append(p)
            elif p.name.lower() != "readme.md":
                self.other_files.append(p)
        self.readme = (f / "README.md").read_text(errors="ignore") if (f / "README.md").exists() else ""
        # objetos R
        self.r_notes, self.r_ok = [], []
        for p in self.other_files:
            if p.suffix.lower() in (".rda", ".rdata", ".rds"):
                rel = str(p.relative_to(f))
                try:
                    objs = advanced.read_r(p)
                    der, notes = advanced.r_object_checks(objs, rel)
                    self.data.derived += der
                    self.r_notes += notes
                    self.r_ok.append(rel)
                    self.data.files.append({"file": rel, "status": "leído (R)", "detail": ", ".join(f"{k} {v.shape[0]}×{v.shape[1]}" for k, v in objs.items())})
                except Exception as e:
                    self.r_notes.append(f"{rel}: no se pudo leer ({type(e).__name__}); instala pyreadr")
        # tablas dentro del PDF
        from .data_index import DataIndex as _DI
        self.ptab = _DI()
        cells, self.ptab_issues, self.ptab_oks, self.ptab_found = advanced.pdf_tables(main, main.name)
        self.ptab.cells = cells
        # re-análisis estadístico desde conteos
        der, oks, notes = advanced.reanalysis(self.data.tables)
        self.data.derived += der
        self.data.checks_ok += oks
        self.reanalysis_notes = notes + self.r_notes
        # código de los autores (opcional)
        self.code_runs = []
        if self.run_code and self.code_files:
            from .extract import Derived as _D
            self.code_runs = advanced.run_code(self.code_files, f)
            for r in self.code_runs:
                for line in r["stdout"].splitlines():
                    for m in re.finditer(r"-?\d+\.\d+|\d{2,}", line):
                        self.data.derived.append(_D(r["file"], "", f"salida de {r['file']}: {line.strip()[:120]}", float(m.group(0))))

    # -------------------------------------------------------------- claims
    def extract_claims(self, k=8):
        S = self.paper.sentences
        abstract = [s for s in S if s.section == "abstract"]
        if len(abstract) < 3:
            abstract = [s for s in S if s.page == 1 and s.section in ("front", "abstract") and len(s.text.split()) > 12]
        disc = [s for s in S if s.section in ("discussion", "conclusion", "conclusions")]
        abstract = [s for s in abstract if not BOILER.search(s.text) and len(s.text.split()) >= 8]
        disc = [s for s in disc if not BOILER.search(s.text)]
        OWN = re.compile(r"\b(we|our|here(in)?|this study|this paper|in this work|nosotros|aquí)\b", re.I)
        BACKGROUND = re.compile(r"(\(\d+(?:[,–-]\s*\d+)*\)|\bpreviously\b|\bhas been\b|\bhave been\b|\bstudies\b|\bprior work\b|\bis known\b|\boffer the promise\b|\bfor many\b|\bit takes\b)", re.I)
        def score(s):
            sc = len(CUES.findall(s.text)) + 1.5 * min(len(numbers_in(s.text)), 3)
            if OWN.search(s.text):
                sc += 2.5
            if BACKGROUND.search(s.text) and not OWN.search(s.text):
                sc -= 3
            return sc
        cand = [(score(s), s) for s in abstract if score(s) >= 1.5]
        cand = sorted(cand, key=lambda x: -x[0])[:k]
        extra = sorted([(score(s), s) for s in disc if re.search(r"\b(we (show|found|demonstrat)|our (results|data|findings))", s.text, re.I)],
                       key=lambda x: -x[0])[:2]
        chosen = sorted({s.id: s for _, s in cand + extra}.values(), key=lambda s: s.id)
        self.abstract = abstract
        return chosen

    # -------------------------------------------------------------- evidencia
    def evaluate(self):
        self.text_issues, self.text_oks = forensics.scan(self.all_sents)
        self.figs = figures.index(self.folder / self.main_name, self.main_name, self.all_sents)
        fi, fo, self.fig_missing = figures.crossref(self.figs, self.all_sents, self.main_name)
        self.text_issues += fi
        self.text_oks += [(None, x) for x in fo]
        gi, go = advanced.grim(self.all_sents)
        self.text_issues += gi + self.ptab_issues
        self.text_oks += [(None, x) for x in go]
        corpus = [tok(s.text) or ["_"] for s in self.all_sents]
        self.bm25 = BM25Okapi(corpus)
        claims = self.extract_claims()
        self.claims = []
        for i, c in enumerate(claims, 1):
            self.claims.append(self._eval_claim(i, c))

    def _eval_claim(self, idx, c):
        words = set(tok(c.text))
        nums = numbers_in(c.text)
        ev, num_status = [], []
        for n in nums:
            found = False
            # (a) datos / recálculo
            hits = self.data.find(n["value"], n["dec"], n["pct"], words)
            good = [h for h in hits if h[2] >= 1][:2]
            for kind, obj, ov in good:
                ev.append({"kind": "data" if kind == "cell" else "recalculated", "loc": obj.loc(),
                           "quote": f"{obj.value:g}" if kind == "cell" else obj.what,
                           "supports": n["raw"], "file": obj.file, "sheet": obj.sheet,
                           "row": int(obj.row) if kind == "cell" else None, "col": obj.col if kind == "cell" else None})
                found = True
            # (a2) celdas de tablas del propio PDF
            if not found:
                for kind, obj, ov in [h for h in self.ptab.find(n["value"], n["dec"], n["pct"], words) if h[2] >= 1][:1]:
                    pg = int(re.search(r"p\.(\d+)", obj.file).group(1))
                    ev.append({"kind": "table", "loc": obj.loc(), "quote": f"{obj.context.strip()[:90]} → {n['raw']}",
                               "supports": n["raw"], "source": self.main_name, "page": pg, "file": obj.file, "row": obj.row, "col": obj.col})
                    found = True
            # (b) tablas/figuras/resultados del propio paper o suplementos
            for s in self.all_sents:
                if s.id == c.id or s.section == "abstract":
                    continue
                if re.search(r"(?<![\d.])" + re.escape(n["raw"].replace("%", "").strip()) + r"(?![\d])", CITE_PAREN.sub(" ", s.text)):
                    if s.label or s.section in ("results", "result") or s.source != self.main_name or len(words & set(tok(s.text))) >= 2:
                        ev.append({"kind": "paper" if s.source == self.main_name else "supplement", "loc": s.loc(),
                                   "quote": s.text[:300], "supports": n["raw"], "sentence_id": s.id,
                                   "source": s.source, "page": s.page})
                        found = True
                        break
            num_status.append((n["raw"], found))
        # figuras/tablas que el claim cita explícitamente
        for key, f in figures.claim_figures(c.text, self.figs):
            ev.append({"kind": "figure", "loc": f"{f['source']} p.{f['page']}, {f['label']}", "quote": f["caption"][:300],
                       "supports": f["label"], "sentence_id": -1, "source": f["source"], "page": f["page"],
                       "bbox": f["bbox"], "image_bbox": f["image_bbox"]})
        # pasaje más relevante (siempre, para trazabilidad del claim cualitativo)
        scores = self.bm25.get_scores(list(words))
        best = sorted(range(len(self.all_sents)), key=lambda i: -scores[i])
        for i in best[:12]:
            s = self.all_sents[i]
            if s.id != c.id and s.section != "abstract" and scores[i] > 4:
                ev.append({"kind": "passage", "loc": s.loc(), "quote": s.text[:300], "supports": "contexto",
                           "sentence_id": s.id, "source": s.source, "page": s.page})
                break
        # problemas forenses ligados
        linked = [iss for iss in self.text_issues + self.data.issues
                  if iss.get("sentence_id") == c.id or any(len(n["raw"]) >= 3 and re.search(r"(?<![\d.])" + re.escape(n["raw"].replace("%", "").strip()) + r"(?![\d])", iss.get("quote", "")) for n in nums)]
        corr = [d for d in self.supp_docs if re.search(r"correct|errat", d.source, re.I)]
        corr_hits = []
        for d in corr:
            for s in d.sentences:
                if any(n["raw"].replace("%", "").strip() in s.text for n in nums) or len(words & set(tok(s.text))) >= 4:
                    corr_hits.append({"kind": "correction", "loc": s.loc(), "quote": s.text[:300], "supports": "fe de erratas",
                                      "sentence_id": s.id, "source": s.source, "page": s.page})
        ev += corr_hits[:2]
        n_num = len(num_status)
        n_ok = sum(f for _, f in num_status)
        data_backed = any(e["kind"] in ("data", "recalculated") for e in ev)
        if any(i["severity"] == "alta" for i in linked):
            verdict = "Contradicted"
            reason = "; ".join(f"{i['type']}: {i['detail']}" for i in linked if i["severity"] == "alta")
            conf = "alta"
        elif n_num and n_ok == n_num:
            verdict = "Verified"
            reason = (f"Los {n_num} valores del claim se reproducen" + (" desde los datos/recálculo" if data_backed else " en tablas/resultados del paper")) + "."
            conf = "alta" if data_backed else "media"
        elif n_num and n_ok > 0:
            verdict = "Verified" if data_backed and n_ok / n_num >= 0.5 else "Cannot be assessed"
            missing = [r for r, f in num_status if not f]
            reason = f"{n_ok}/{n_num} valores encontrados; sin evidencia para: {', '.join(missing)}."
            conf = "media" if verdict == "Verified" else "baja"
        else:
            verdict = "Cannot be assessed"
            reason = ("Claim cualitativo: no hay un valor que recalcular; se cita el pasaje más relevante." if not n_num
                      else "Ningún valor del claim aparece en los datos, tablas ni resultados disponibles.")
            conf = "baja"
        if corr_hits and verdict == "Verified":
            reason += " Atención: hay una fe de erratas relacionada."
        return {"id": f"C{idx}", "claim": c.text, "loc": c.loc(), "sentence_id": c.id, "source": c.source, "page": c.page,
                "verdict": verdict, "verdict_es": VERDICT_ES[verdict], "confidence": conf, "reason": reason,
                "evidence": ev, "issues": linked}

    # -------------------------------------------------------------- guardia de citas
    def citation_guard(self):
        """Cada cita debe existir literalmente en su fuente. Si no, se elimina (cero invenciones)."""
        checked = dropped = 0
        cell_vals = {(c.loc()): c.value for c in self.data.cells}
        der = {d.loc(): d.what for d in self.data.derived}
        for c in self.claims:
            keep = []
            for e in c["evidence"]:
                checked += 1
                ok = False
                if e["kind"] == "table":
                    page_text = self.docs[e["source"]].pages[e["page"] - 1]
                    ok = e["supports"].replace("%", "").strip() in page_text
                elif "sentence_id" in e:
                    page_text = self.docs[e["source"]].pages[e["page"] - 1]
                    ok = norm(e["quote"])[:120] in page_text or _loose_in(e["quote"], page_text)
                elif e["kind"] == "data":
                    ok = e["loc"] in cell_vals and f"{cell_vals[e['loc']]:g}" == e["quote"]
                elif e["kind"] == "recalculated":
                    ok = der.get(e["loc"]) == e["quote"]
                e["guard"] = "verificada" if ok else "eliminada"
                if ok:
                    keep.append(e)
                else:
                    dropped += 1
            c["evidence"] = keep
            if not keep and c["verdict"] == "Verified":
                c["verdict"], c["verdict_es"], c["confidence"] = "Cannot be assessed", VERDICT_ES["Cannot be assessed"], "baja"
                c["reason"] += " (Evidencia descartada por la guardia de citas.)"
        self.guard = {"checked": checked, "dropped": dropped, "kept": checked - dropped}

    # -------------------------------------------------------------- datos y código
    def data_code_check(self):
        res = {"verified": list(self.data.checks_ok), "failed": [f"{i['type']} — {i['where']}: {i['detail']}" for i in self.data.issues],
               "not_run": [], "files": self.data.files}
        for ok_s, msg in self.text_oks[:14]:
            res["verified"].append(f"{ok_s.loc()}: {msg}" if ok_s is not None else msg)
        res["verified"] += self.ptab_oks[:10]
        res["reanalysis"] = self.reanalysis_notes
        res["pdf_tables"] = self.ptab_found
        for r in self.code_runs:
            (res["verified"] if r["status"] == "ok" else res["failed"]).append(f"{r['file']}: ejecutado → {r['status']}. {r['detail'][-160:] if r['status'] != 'ok' else ''}")
        for p in self.code_files:
            rel = str(p.relative_to(self.folder))
            if p.suffix.lower() == ".py":
                try:
                    py_compile.compile(str(p), doraise=True)
                    if not self.run_code:
                        res["not_run"].append(f"{rel}: sintaxis válida; no se ejecutó por seguridad (usa --run-code para ejecutarlo en una copia aislada).")
                except py_compile.PyCompileError as e:
                    res["failed"].append(f"{rel}: error de sintaxis — {str(e)[:120]}")
            elif not self.run_code:
                res["not_run"].append(f"{rel}: requiere {p.suffix.lstrip('.').upper()} runtime; no ejecutado (usa --run-code).")
        for p in self.other_files:
            rel = str(p.relative_to(self.folder))
            if p.suffix.lower() in (".rda", ".rdata", ".rds"):
                if rel in self.r_ok:
                    res["verified"].append(f"{rel}: objetos R leídos y re-analizados (ver re-análisis)")
                else:
                    res["not_run"].append(f"{rel}: objeto R; se necesita pyreadr para leerlo.")
            elif p.suffix.lower() not in (".rd", "") and p.name not in ("DESCRIPTION", "LICENSE"):
                res["not_run"].append(f"{rel}: formato no soportado.")
        if not self.data.files and not self.code_files:
            res["not_run"].append("No se entregaron datos ni código: solo se puede revisar la consistencia interna del texto.")
        self.dc = res

    # -------------------------------------------------------------- dossier
    def build(self):
        self.load()
        self.evaluate()
        self.citation_guard()
        self.data_code_check()
        texts = [(s.loc(), s.text) for s in self.all_sents] + [("README.md", self.readme)]
        self.datasets = forensics.find_datasets(texts)
        self.crossref = None
        if self.online:
            forensics.check_online(self.datasets)
            doi = advanced.find_doi(self.readme, " ".join(self.paper.pages[:2]))
            if doi:
                try:
                    self.crossref = advanced.crossref(doi)
                except Exception as e:
                    self.crossref = {"doi": doi, "error": type(e).__name__, "updates": []}
        return self.dossier()

    def dossier(self):
        abstract_txt = " ".join(s.text for s in self.abstract)
        words = abstract_txt.split()
        summary = " ".join(words[:150]) + ("…" if len(words) > 150 else "")
        m = re.search(r"^#\s+(.+)$", self.readme, re.M)
        title = m.group(1).strip() if m else (_title_by_font(self.folder / self.main_name) or _title(self.paper))
        problems = [i for i in self.text_issues + self.data.issues]
        corrections = [d.source for d in self.supp_docs if re.search(r"correct|errat", d.source, re.I)]
        for cs in corrections:
            sents = self.docs[cs].sentences
            first = next((s for s in sents if re.search(r"should (read|be)|incorrect|error|corrected|regret|wrong|mislabel", s.text, re.I)), None) \
                or next((s for s in sents if len(s.text) > 40), None)
            problems.append({"type": "Fe de erratas publicada", "severity": "media", "where": first.loc() if first else cs,
                             "source": cs, "page": first.page if first else 1, "sentence_text": first.text if first else "",
                             "detail": (first.text[:250] if first else "Existe una corrección oficial del artículo."),
                             "quote": ""})
        cr = getattr(self, "crossref", None)
        if cr:
            for u in cr.get("updates", []):
                t = u["type"].lower()
                local = any(re.search(r"correct|errat", d.source, re.I) for d in self.supp_docs)
                if "retract" in t or "withdraw" in t:
                    problems.append({"type": "Paper retractado (Crossref)", "severity": "alta", "where": f"doi:{u['doi']}",
                                     "detail": f"Crossref registra una {u['type']} del {u['date']} ({u['doi']}).", "quote": ""})
                elif not local or "correct" not in t:
                    problems.append({"type": f"Actualización publicada: {u['type']} (Crossref)", "severity": "media", "where": f"doi:{u['doi']}",
                                     "detail": f"Crossref registra una {u['type']} del {u['date']} ({u['doi']}) que no venía en la carpeta.", "quote": ""})
        missing = []
        if not self.data.files:
            missing.append("No hay datos tabulares disponibles: los resultados no se pueden reproducir.")
        if re.search(r"transcrib|extract|caption", self.readme, re.I):
            missing.append("Los datos provistos son transcripciones de tablas/figuras publicadas, no datos a nivel de participante: la reproducción es de consistencia, no un re-análisis completo.")
        if not self.code_files:
            missing.append("No se proporcionó código de análisis.")
        if re.search(r"(participant|individual|raw).{0,60}(not|un)available|unavailable", self.readme, re.I):
            missing.append("El README indica que los datos individuales/originales no están disponibles.")
        if not any(re.search(r"95\s*%\s*(CI|confidence)", s.text, re.I) for s in self.abstract):
            missing.append("El resumen no reporta intervalos de confianza para sus estimaciones principales.")
        missing += getattr(self, "fig_missing", [])[:4]
        cba = [c for c in self.claims if c["verdict"] == "Cannot be assessed"]
        questions = []
        for p in problems:
            if p["type"] != "Fe de erratas publicada":
                questions.append(f"En {p['where']}: {p['detail']} ¿Pueden aclarar o corregir este valor?")
            else:
                questions.append(f"¿Qué resultados cambian con la corrección publicada ({p['where']}) y afectan las conclusiones principales?")
        for c in cba[:3]:
            questions.append(f"Para el claim {c['id']} (“{c['claim'][:90]}…”), ¿pueden compartir los datos o el análisis que lo sustentan?")
        if not self.code_files:
            questions.append("¿Pueden publicar el código del análisis para permitir la reproducción completa?")
        n_contra = sum(c["verdict"] == "Contradicted" for c in self.claims)
        n_ver = sum(c["verdict"] == "Verified" for c in self.claims)
        high = [p for p in problems if p["severity"] == "alta"]
        assessable = (n_ver + n_contra) / max(len(self.claims), 1)
        if n_contra >= 2 or (n_contra and len(high) >= 2):
            rec = "Major revision"
        elif n_contra or high or corrections:
            rec = "Minor revision" if not n_contra else "Major revision"
        elif n_ver == len(self.claims) and self.claims:
            rec = "Accept"
        else:
            rec = "Minor revision"
        conf = "Alta" if assessable >= 0.6 else "Media" if assessable >= 0.3 else "Baja"
        rec_reason = (f"{n_ver} claims verificados, {n_contra} contradichos y {len(cba)} no evaluables de {len(self.claims)}; "
                      f"{len(high)} problemas de severidad alta; {'hay fe de erratas' if corrections else 'sin fe de erratas'}. "
                      f"La confianza refleja qué fracción de los claims se pudo comprobar con evidencia ({assessable:.0%}).")
        return {
            "paper_id": self.paper_id, "main_pdf": self.main_name, "title": title, "summary": summary, "claims": self.claims,
            "data_code_check": self.dc, "reporting_gaps": {"documented_problems": problems, "missing_information": missing},
            "questions": questions, "recommendation": {"decision": rec, "confidence": conf, "reason": rec_reason},
            "datasets": self.datasets, "citation_guard": self.guard, "crossref": cr,
            "figures": [{k: v for k, v in f.items()} for f in sorted(self.figs.values(), key=lambda f: (f["label"][0], f["page"]))],
            "run": {"seconds": round(time.time() - self.t0, 2), "cost_usd": 0.0, "llm_calls": 0,
                    "sentences": len(self.all_sents), "data_cells_indexed": len(self.data.cells),
                    "recalculated_values": len(self.data.derived)},
        }


def _loose_in(quote, page):
    a = re.sub(r"[^a-z0-9]", "", quote.lower())[:100]
    b = re.sub(r"[^a-z0-9]", "", page.lower())
    return len(a) > 10 and a in b


def _title(doc):
    p1 = doc.sentences[:15]
    for s in p1:
        if 6 <= len(s.text.split()) <= 30 and not re.search(r"(vol\.|doi|©|copyright|http|proc\.|received)", s.text, re.I):
            return s.text
    return doc.source


def _title_by_font(pdf):
    """Título = la línea de letra más grande de la primera página que parezca un título (4–40 palabras)."""
    try:
        import pymupdf
        page = pymupdf.open(pdf)[0]
        lines = []
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                t = " ".join(sp["text"].strip() for sp in l["spans"] if sp["text"].strip())
                if t:
                    lines.append((round(max(sp["size"] for sp in l["spans"]), 1), l["bbox"][1], t))
        for size in sorted({x[0] for x in lines}, reverse=True)[:5]:
            grp = sorted([x for x in lines if abs(x[0] - size) < 0.6], key=lambda x: x[1])
            txt = re.sub(r"\s+", " ", " ".join(x[2] for x in grp)).strip()
            n = len(txt.split())
            if 4 <= n <= 40 and not re.search(r"(journal|vol\.|doi|www\.|research article|report)", txt, re.I):
                return txt
        return None
    except Exception:
        return None
