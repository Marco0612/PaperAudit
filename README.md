# PaperAudit: el revisor que no puede inventar

**AI Robotix Hackathon 2026.** PaperAudit revisa papers científicos contra su propia evidencia. Rehace los números a partir de los datos, repite las pruebas estadísticas, revisa las tablas del PDF y escribe un dossier en el que **cada hallazgo apunta a su fuente exacta**: archivo, página, tabla, celda o coordenadas en el PDF. También entrega el **paper anotado**, con las marcas de un revisor.

> No resume papers: los **audita**. Cada afirmación termina como **Verified / Contradicted / Cannot be assessed**. Una *guardia de citas* vuelve a buscar cada cita literalmente en su fuente antes de publicarla, así que no puede haber evidencia inventada.

![Z reportado 2.44 frente a Z recalculado 5.07](docs/img/hallazgo_z.jpg)
*Hallazgo real: el Z del paper no sale de sus propios números.*

## Un solo comando
```bash
pip install -r requirements.txt
python run.py papers/                    # colección (una carpeta por paper) o la carpeta de un solo paper
python run.py papers/ --online           # + datasets citados y correcciones/retractaciones en Crossref
python run.py papers/ --run-code         # + ejecuta el código de los autores en una copia aislada
```
Salida por paper en `outputs/<paper_id>/`:
| Archivo | Contenido |
|---|---|
| `dossier.md` | Dossier de 7 secciones (formato de la competencia) |
| `dossier.json` | Lo mismo, legible por máquina, con las coordenadas de cada marca en el PDF |
| `dossier.html` | Dossier + mapa de evidencia interactivo (funciona offline) |
| `paper_anotado.pdf` | El PDF original con anotaciones nativas (subrayados, resaltados, recuadros y notas) |
| `../collection_summary.md` | Resumen de la colección: temas y datos compartidos, conflictos y evidencia faltante |

### Interfaz web
```bash
python server.py          # abre http://localhost:8000
```
Arrastras el PDF (y, si los tienes, datos, suplementos y código). La interfaz muestra el **paper anotado**, los problemas encontrados, cada afirmación con su evidencia y el mapa de evidencia. Al hacer clic en una cita se abre la página con el pasaje resaltado o la fila del CSV/XLSX con la celda marcada. Usa FastAPI y HTML/JS propio, sin CDNs.

### Otras formas de correrlo
- **Kaggle:** `notebooks/PaperAudit_kaggle.ipynb` (Add Input → datos de la competencia → *Run All*).
- **Docker:** `docker build -t paperaudit . && docker run -v $PWD/papers:/app/papers -v $PWD/outputs:/app/outputs paperaudit`

### Formato de carpeta (el de la competencia)
```
<paper_id>/paper.pdf               obligatorio
<paper_id>/data/*.csv|xlsx|xls|rda opcional: se indexa celda por celda y se re-analiza
<paper_id>/supplements/*.pdf       opcional: evidencia adicional; "correction"/"erratum" se detecta como fe de erratas
<paper_id>/code/*.py|*.R           opcional: se valida y, con --run-code, se ejecuta aislado
<paper_id>/README.md               opcional: título, DOI y notas de disponibilidad de datos
```
**Variables de entorno y API keys: ninguna.** No usa modelos de lenguaje.

![Paper anotado en la interfaz](docs/img/paper_anotado.png)
*Cada señalamiento queda marcado sobre la página del PDF.*

## Cómo funciona
```
PDF + suplementos ─► oraciones {archivo, página, sección, Tabla/Fig.} + tablas del PDF como celdas
CSV/XLSX/RDA     ─► índice de celdas {archivo, hoja, fila, columna} + miles de valores recalculados
                    + re-análisis: χ²/OR por grupo, homogeneidad y tendencia, ± vs error estándar
        │
Afirmaciones del abstract/conclusión (filtra afiliaciones y pies de página)
        │
Cada número ─► ¿se reproduce en los datos? ─► ¿en una tabla del PDF? ─► ¿en Resultados/Figuras?
Forense     ─► statcheck · Z desde "a ± s" · k/n vs % (texto y tablas) · IC 95% · GRIM · p ∈ [0,1] · Σ frecuencias
Contexto    ─► fe de erratas local + Crossref (correcciones/retractaciones) · datasets citados
        │
Veredicto + confianza ─► guardia de citas ─► dossier · paper anotado · mapa · resumen de colección
```

## Qué lo hace distinto
| Funcionalidad | Criterio de la rúbrica |
|---|---|
| **Guardia de citas**: cada cita se vuelve a comprobar literalmente en su página o celda; si no está, se elimina | Trazabilidad (25) y regla de cita inventada = 0 |
| **Paper anotado** (en la interfaz y como PDF): afirmaciones subrayadas por veredicto, números enmarcados, evidencia resaltada y problemas al margen, con coordenadas exactas en el JSON | Trazabilidad (25) |
| **Reproductor de números**: recalcula %, tasas, conteos, totales, medias y medianas desde los datos, con coincidencia **por contexto** | Calidad de revisión (30) |
| **Re-análisis estadístico** desde conteos: χ² y OR por grupo, homogeneidad y tendencia (Cochran-Armitage), comprobación de errores estándar | Calidad de revisión (30) |
| **Figuras y referencias cruzadas**: índice de cada figura/tabla con leyenda, página y recuadro; las afirmaciones que citan "Fig. 2B" se enlazan a esa figura (resaltada en el PDF anotado); revisa figuras y paneles citados que no existen y figuras nunca citadas | Trazabilidad (25) y calidad (30) |
| **Tablas del PDF como celdas**: porcentajes contra conteos y evidencia con fila y columna | Calidad (30) y trazabilidad (25) |
| **Forense determinista**: statcheck, Z recalculado, IC, GRIM, p imposibles, frecuencias | Calidad de revisión (30) |
| **Fe de erratas y Crossref**: correcciones locales y registradas, retractaciones | Calidad de revisión |
| **Datos en R** (`.rda`) leídos y re-analizados; **código de los autores** ejecutado aislado (opcional) | Chequeo de datos y código |
| **"Cannot be assessed" honesto** cuando no hay evidencia | Juicio ante incertidumbre (10) |
| **Datasets citados**: GEO, SRA, Synapse, dbGaP, EGA, ArrayExpress, PDB, Zenodo/Figshare/Dryad, GitHub, cohortes | Chequeo de datos |
| **0 LLM, $0, ~3 s de auditoría por paper (~5 s con el PDF anotado)** | Velocidad (10) y costo (10) |
| **Un comando, notebook de Kaggle, Docker, interfaz web**; nunca deja un paper sin dossier | Reproducibilidad (10) |

![Evidencia hasta la celda](docs/img/evidencia_celda.png)
*Cada afirmación apunta a la fila y columna exacta de los datos.*

## Qué encontró en el set inicial
- **Strittmatter 1993 (APOE4):** el abstract reporta `0.50 ± 0.06` contra `0.16 ± 0.03` con **Z = 2.44, P = 0.014**. Con esos mismos valores, Z = **5.07** (p ≈ 4·10⁻⁷). El re-análisis de la Tabla 1 (ε4: 86/166 contra 29/182) da χ² = 50.5, p ≈ 10⁻¹², OR = 5.7. La asociación se sostiene, pero el estadístico reportado **no se puede reproducir** → *Contradicted*, *Major revision*. Además confirma que los ± son errores estándar binomiales sobre cromosomas (2n).
- **Meigs 2008:** verifica los C-statistics de la Tabla 3 desde el CSV (con cada estimado dentro de su IC), rehace la tendencia de incidencia por puntaje genético (6.8% → 10.8% → 16.9%; Cochran-Armitage p ≈ 8·10⁻⁶) y detecta la fe de erratas (P-valor de rs864745 y curvas de la Fig. 1A).
- **Cohen 2018 (CancerSEEK):** reproduce "7 de 812 controles" y la especificidad >99% desde el workbook S1–S11.
- **Parsons 2008:** lee `ParsonsGBM08.rda`, recalcula la frecuencia de alteración por gen y verifica el 12% de IDH1. También comprueba los porcentajes de la Tabla 2 del PDF (p. ej., TP53 37/105 = 35%).
- **Mathys 2019:** reproduce 80,660 núcleos y 48 individuos, detecta la *Author Correction* y lista las accesiones Synapse y la cohorte ROSMAP.

![Mapa de evidencia](docs/img/mapa_evidencia.png)
*Mapa de afirmaciones, datos, tablas y figuras.*

## Documentos
- [Documento del proyecto](docs/project_document.md)
- [Caso de fallo documentado](docs/failure_case.md)
- [Detalles de ejecución: modelos, tiempo y costo](docs/run_details.md)
- [Cumplimiento de requisitos y rúbrica](docs/cumplimiento.md)
- Video: https://drive.google.com/file/d/1PdTXQExz2iefTQs-nWfbvm6HWZpCzbgT/view

## Créditos
Librerías de código abierto: PyMuPDF (lectura, tablas y anotación de PDF), pandas, openpyxl, python-calamine, xlrd, pyreadr, SciPy, rank-bm25, Markdown, FastAPI, Uvicorn, requests y vis-network 9.1.9 (Apache-2.0/MIT, embebido en `paperaudit/assets/`). Métodos de referencia: statcheck (Nuijten et al., 2016), GRIM (Brown & Heathers, 2017), prueba de tendencia de Cochran-Armitage. Datos: colección inicial de AI Robotix (no incluida en el repo). API pública de Crossref (opcional, `--online`). No se usaron modelos de lenguaje en el sistema.
