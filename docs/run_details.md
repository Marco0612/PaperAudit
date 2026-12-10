# Detalles de ejecución

| | |
|---|---|
| **Modelos de IA / LLM** | **Ninguno.** Pipeline 100% determinista: extracción de PDF (PyMuPDF), BM25 (rank-bm25 0.2.2) para buscar pasajes y estadística clásica (SciPy) para recalcular |
| **Proveedores de API externos** | Ninguno por defecto. Con `--online`: API pública de Crossref (gratis, sin key) y peticiones HTTP GET a los repositorios citados |
| **Variables de entorno** | Ninguna obligatoria. Opcionales para la interfaz: `HOST`, `PORT`, `NO_BROWSER` |
| **Librerías** | Python 3.10+, PyMuPDF 1.24+, pandas 2/3, openpyxl, python-calamine, xlrd, pyreadr, SciPy 1.10+, Markdown, requests, FastAPI + Uvicorn (interfaz), vis-network 9.1.9 (embebido) |
| **Hardware** | CPU de laptop, sin GPU |
| **Costo por paper** | **$0.00** |
| **Costo por colección** | **$0.00** |

## Tiempo medido (colección inicial, una corrida, CPU de 1 núcleo)
| Paper | Datos | Auditoría | Con PDF anotado |
|---|---|---|---|
| 01 Meigs 2008 | 2 CSV + 5 tablas del PDF | 3.3 s | 4.2 s |
| 02 Cohen 2018 | XLSX de 11 hojas (~83k celdas) | 1.1 s | 2.0 s |
| 03 Strittmatter 1993 | 2 CSV | 1.3 s | 2.0 s |
| 04 Parsons 2008 | 2 CSV + `.rda` (4 objetos R) + 4 tablas del PDF | 1.8 s | 2.5 s |
| 05 Mathys 2019 | 8 hojas de cálculo (~656k celdas) + 3 PDFs suplementarios | 8.1 s | 14.2 s |
| **Colección completa** | | **≈ 15.6 s** | **≈ 25 s (≈ 5 s por paper)** |

- El tiempo crece con el tamaño de los datos. Cada hoja se lee hasta 6,000 filas (`nrows`, `paperaudit/data_index.py`) y se buscan tablas en hasta 6 páginas con leyenda "Table N" por PDF.
- `--online` agrega ~1–3 s por paper (Crossref + repositorios).
- `--run-code` agrega el tiempo del código de los autores (límite de 60 s por archivo).

## Reproducir
```bash
pip install -r requirements.txt
python run.py papers/      # escribe outputs/
```
Mismo input → mismo output, sin aleatoriedad.
