"""PaperAudit — un solo comando.

Uso:
    python run.py <carpeta>            # carpeta de un paper o de una colección de papers
    python run.py <carpeta> --online   # además comprueba que los datasets citados respondan
Salida: outputs/<paper_id>/dossier.{md,json,html} y outputs/collection_summary.md
"""
import argparse
import json
import sys
import time
from pathlib import Path

from paperaudit import annotate
from paperaudit.audit import PaperAudit
from paperaudit.report import collection_summary, to_html_safe, to_markdown


def paper_folders(root: Path):
    if list(root.glob("*.pdf")):
        return [root]
    return sorted(p for p in root.iterdir() if p.is_dir() and list(p.rglob("*.pdf")))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--online", action="store_true", help="comprueba datasets citados y consulta Crossref (correcciones/retractaciones)")
    ap.add_argument("--run-code", action="store_true", help="ejecuta el código de los autores en una copia aislada con límite de tiempo")
    ap.add_argument("--no-pdf", action="store_true", help="no exportar el PDF anotado")
    a = ap.parse_args()
    root, out = Path(a.folder), Path(a.out)
    folders = paper_folders(root)
    if not folders:
        sys.exit(f"No encontré PDFs en {root}")
    t0, dossiers = time.time(), []
    for f in folders:
        tp = time.time()
        try:
            d = PaperAudit(f, online=a.online, run_code=a.run_code).build()
        except Exception as e:  # nunca dejar un paper sin revisión
            d = {"paper_id": f.name, "title": f.name, "summary": "", "claims": [], "error": str(e),
                 "data_code_check": {"verified": [], "failed": [str(e)], "not_run": [], "files": []},
                 "reporting_gaps": {"documented_problems": [], "missing_information": [f"No se pudo procesar: {e}"]},
                 "questions": [], "recommendation": {"decision": "Major revision", "confidence": "Baja", "reason": "Fallo de lectura."},
                 "datasets": [], "citation_guard": {"checked": 0, "dropped": 0, "kept": 0},
                 "run": {"seconds": 0, "cost_usd": 0.0, "llm_calls": 0}}
        dossiers.append(d)
        od = out / d["paper_id"]
        od.mkdir(parents=True, exist_ok=True)
        if d.get("claims") and not a.no_pdf:
            try:
                d["annotated"] = annotate.build(f, d)
                d["annotated_pdfs"] = [Path(x).name for x in annotate.export_pdfs(f, d["annotated"], od)]
            except Exception as e:
                d["annotate_error"] = str(e)
        d["run"]["seconds_with_annotated_pdf"] = round(time.time() - tp, 2)
        (od / "dossier.json").write_text(json.dumps(d, ensure_ascii=False, indent=2, default=str))
        (od / "dossier.md").write_text(to_markdown(d))
        (od / "dossier.html").write_text(to_html_safe(d))
        cs = d["claims"]
        print(f"✔ {d['paper_id']}: {sum(c['verdict']=='Verified' for c in cs)} verificados, "
              f"{sum(c['verdict']=='Contradicted' for c in cs)} contradichos, "
              f"{sum(c['verdict']=='Cannot be assessed' for c in cs)} no evaluables → "
              f"{d['recommendation']['decision']} ({d['run']['seconds']} s auditoría, {d['run']['seconds_with_annotated_pdf']} s con PDF anotado)")
    (out / "collection_summary.md").write_text(collection_summary(dossiers))
    print(f"\nListo: {len(dossiers)} papers en {time.time()-t0:.1f} s · costo $0.00 · resultados en {out}/")


if __name__ == "__main__":
    main()
