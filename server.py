"""PaperAudit — servidor web.  Ejecutar:  python server.py   →  http://localhost:8000"""
import json
import shutil
import threading
import uuid
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from fastapi.responses import Response
from paperaudit import annotate
from paperaudit.audit import PaperAudit
from paperaudit.data_index import _fix_header, load_tables_raw
from paperaudit.report import graph, to_html_safe, to_markdown

ROOT = Path(__file__).parent
JOBS = ROOT / ".jobs"
SAMPLES = ROOT / "papers"
JOBS.mkdir(exist_ok=True)
app = FastAPI(title="PaperAudit")
app.mount("/assets", StaticFiles(directory=ROOT / "paperaudit" / "assets"), name="assets")
RESULTS = {}


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "web" / "index.html").read_text(encoding="utf-8")


@app.get("/api/samples")
def samples():
    if not SAMPLES.exists():
        return []
    return [{"id": p.name, "pdf": (p / "paper.pdf").exists()} for p in sorted(SAMPLES.iterdir()) if p.is_dir() and list(p.rglob("*.pdf"))]


def _run(job: str, folder: Path, name: str, online: bool, run_code: bool = False):
    d = PaperAudit(folder, online=online, run_code=run_code).build()
    d["paper_id"] = name
    d["job"] = job
    d["graph"] = graph(d)
    try:
        d["annotated"] = annotate.build(folder, d)
        d["annotated_pdfs"] = [Path(x).name for x in annotate.export_pdfs(folder, d["annotated"], JOBS / job)]
    except Exception as e:  # la vista anotada nunca debe tumbar la revisión
        d["annotated"] = []
        d["annotate_error"] = str(e)
    RESULTS[job] = (folder, d)
    (JOBS / job / "dossier.json").write_text(json.dumps(d, ensure_ascii=False, default=str))
    return d


@app.post("/api/audit")
async def audit(pdf: UploadFile = File(...), data: list[UploadFile] = File(default=[]),
                supplements: list[UploadFile] = File(default=[]), code: list[UploadFile] = File(default=[]),
                online: bool = False, run_code: bool = False):
    if not pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "El paper debe ser un PDF")
    job = uuid.uuid4().hex[:10]
    folder = JOBS / job / "paper"
    folder.mkdir(parents=True)
    (folder / "paper.pdf").write_bytes(await pdf.read())
    for sub, files in (("data", data), ("supplements", supplements), ("code", code)):
        for f in files:
            if f.filename:
                (folder / sub).mkdir(exist_ok=True)
                (folder / sub / Path(f.filename).name).write_bytes(await f.read())
    return _run(job, folder, Path(pdf.filename).stem, online, run_code)


@app.post("/api/audit_sample/{name}")
def audit_sample(name: str, online: bool = False, run_code: bool = False):
    src = (SAMPLES / name).resolve()
    if not src.is_dir() or SAMPLES.resolve() not in src.parents:
        raise HTTPException(404, "Ejemplo no encontrado")
    job = uuid.uuid4().hex[:10]
    folder = JOBS / job / "paper"
    shutil.copytree(src, folder)
    return _run(job, folder, name, online, run_code)


def _job(job):
    if job not in RESULTS:
        p = JOBS / job / "dossier.json"
        if not p.exists():
            raise HTTPException(404, "Revisión no encontrada")
        RESULTS[job] = (JOBS / job / "paper", json.loads(p.read_text()))
    return RESULTS[job]


@app.get("/api/file/{job}/{path:path}")
def file(job: str, path: str):
    folder, _ = _job(job)
    p = (folder / path).resolve()
    if folder.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="application/pdf" if p.suffix.lower() == ".pdf" else None)


@app.get("/api/page/{job}")
def page_png(job: str, source: str, page: int):
    folder, _ = _job(job)
    p = (folder / source).resolve()
    if folder.resolve() not in p.parents or not p.is_file() or p.suffix.lower() != ".pdf":
        raise HTTPException(404)
    cache = JOBS / job / "pages" / f"{source.replace('/', '__')}_{page}.png"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(annotate.render_png(folder, source, page))
    return Response(cache.read_bytes(), media_type="image/png")


@app.get("/api/row/{job}")
def row(job: str, file: str, row: int, sheet: str = ""):
    """Devuelve la fila exacta de un archivo de datos para mostrarla junto a la cita."""
    folder, _ = _job(job)
    p = (folder / file).resolve()
    if folder.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404)
    book = load_tables_raw(p)
    raw = book.get(sheet) if sheet in book else next(iter(book.values()))
    df, title, _ = _fix_header(raw)
    if row not in df.index:
        raise HTTPException(404, "Fila no encontrada")
    r = df.loc[row]
    return {"title": title, "columns": [str(c) for c in df.columns][:30],
            "values": ["" if str(v) == "nan" else str(v) for v in list(r.values)[:30]]}


@app.get("/api/report/{job}.{fmt}")
def report(job: str, fmt: str):
    _, d = _job(job)
    if fmt == "md":
        return PlainTextResponse(to_markdown(d), headers={"Content-Disposition": f'attachment; filename="{d["paper_id"]}_dossier.md"'})
    if fmt == "html":
        return HTMLResponse(to_html_safe(d), headers={"Content-Disposition": f'attachment; filename="{d["paper_id"]}_dossier.html"'})
    if fmt == "pdf":
        p = JOBS / job / "paper_anotado.pdf"
        if not p.exists():
            raise HTTPException(404, "No hay PDF anotado")
        return FileResponse(p, media_type="application/pdf", filename=f'{d["paper_id"]}_anotado.pdf')
    if fmt == "json":
        return PlainTextResponse(json.dumps(d, ensure_ascii=False, indent=2, default=str), media_type="application/json",
                                 headers={"Content-Disposition": f'attachment; filename="{d["paper_id"]}_dossier.json"'})
    raise HTTPException(404)


if __name__ == "__main__":
    if not __import__("os").environ.get("NO_BROWSER"):
        threading.Timer(1.2, lambda: webbrowser.open("http://localhost:8000")).start()
    import os
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="warning")
