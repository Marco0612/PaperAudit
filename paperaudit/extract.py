"""Lectura de papers (PDF) y de archivos de datos, con ubicaciones exactas."""
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

SECTION_NAMES = (
    "abstract|summary|introduction|background|results?|methods?|materials and methods|methodology|"
    "experimental procedures|discussion|conclusions?|references and notes|references|literature cited|"
    "acknowledgments?|acknowledgements?|supplementary materials|online methods|data availability"
)
SECTION_RE = re.compile(rf"^\s*(\d+(\.\d+)*\.?\s*)?({SECTION_NAMES})\s*:?\s*$", re.I)
LABEL_RE = re.compile(r"^\s*(Table|Fig\.?|Figure|TABLE|FIG\.?)\s*(S?\d+[A-Za-z]?)", re.I)
STOP_SECTIONS = re.compile(r"^(references|references and notes|literature cited|acknowledg)", re.I)


@dataclass
class Sentence:
    id: int
    source: str          # paper.pdf o supplements/x.pdf
    page: int
    section: str
    label: str           # "Table 1", "Fig. 2" o ""
    text: str

    def loc(self):
        s = f"{self.source} p.{self.page}"
        if self.label:
            s += f", {self.label}"
        elif self.section:
            s += f", {self.section.title()}"
        return s


@dataclass
class Document:
    source: str
    pages: list = field(default_factory=list)       # texto normalizado por página
    sentences: list = field(default_factory=list)


def norm(t):
    t = t.replace("−", "-").replace("–", "-").replace("—", "-").replace("·", ".")
    t = t.replace("ﬁ", "fi").replace("ﬂ", "fl").replace(" ", " ")
    return re.sub(r"\s+", " ", t).strip()


def read_pdf(path: Path, source: str, start_id=0) -> Document:
    doc = pymupdf.open(path)
    out = Document(source=source)
    section, stop = "front", False
    sid = start_id
    for pno, page in enumerate(doc, start=1):
        out.pages.append(norm(page.get_text()))
        for block in page.get_text("blocks"):
            raw = block[4]
            text = norm(raw.replace("-\n", ""))
            if not text:
                continue
            m = SECTION_RE.match(text)
            if m and len(text) < 45:
                section = m.group(3).lower()
                stop = bool(STOP_SECTIONS.match(section))
                continue
            first = text.split(" ")[0].upper().rstrip(".:")
            if first in ("ABSTRACT", "SUMMARY") and section == "front":
                section = "abstract"
            if stop:
                continue
            lm = LABEL_RE.match(text)
            label = f"{lm.group(1).title().rstrip('.')} {lm.group(2)}".replace("Fig ", "Fig. ") if lm else ""
            for s in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", text):
                if len(s.split()) >= 5:
                    out.sentences.append(Sentence(sid, source, pno, section, label, s))
                    sid += 1
    return out


# ---------------- Datos ----------------
@dataclass
class Cell:
    file: str
    sheet: str
    row: int      # fila como en Excel/CSV (1 = encabezado)
    col: str
    value: float
    context: str  # texto de la fila para verificar contexto

    def loc(self):
        sh = f" [{self.sheet}]" if self.sheet else ""
        return f"{self.file}{sh} fila {self.row}, columna '{self.col}'"


@dataclass
class Derived:
    file: str
    sheet: str
    what: str     # descripción del cálculo
    value: float

    def loc(self):
        sh = f" [{self.sheet}]" if self.sheet else ""
        return f"{self.file}{sh} (recalculado: {self.what})"


DATA_EXT = {".csv", ".tsv", ".txt", ".xlsx", ".xls", ".xlsm"}
CODE_EXT = {".py", ".r", ".ipynb", ".m", ".jl", ".sh", ".do", ".sas", ".rmd"}
MAX_ROWS = 6000


def load_tables(path: Path, rel: str):
    import pandas as pd
    ext = path.suffix.lower()
    try:
        if ext in (".csv", ".tsv", ".txt"):
            sep = "\t" if ext != ".csv" else ","
            return {"": pd.read_csv(path, sep=sep, nrows=MAX_ROWS, low_memory=False)}
        try:
            book = pd.read_excel(path, sheet_name=None, nrows=MAX_ROWS, engine="calamine")
        except Exception:
            book = pd.read_excel(path, sheet_name=None, nrows=MAX_ROWS)
        return book
    except Exception as e:
        return {"__error__": str(e)}
