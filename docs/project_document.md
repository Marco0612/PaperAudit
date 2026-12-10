# PaperAudit: documento del proyecto

## 1. Idea central
Los revisores con LLM (Black Spatula, YesNoError) encuentran errores, pero tienen falsos positivos y pueden inventar citas. Las herramientas deterministas (statcheck, GRIM) son confiables, pero solo revisan estadísticas sueltas. **PaperAudit junta lo mejor de los dos lados:** un pipeline determinista que lee el paper, sus datos y sus suplementos, **rehace lo que se puede rehacer** y escribe un dossier completo donde toda evidencia pasó por una *guardia de citas*.

Principio de diseño: **"si no lo puedo señalar, no lo afirmo"**.

## 2. Cómo lee cada paper (`paperaudit/extract.py`)
- PyMuPDF extrae el texto por bloques. Cada oración guarda `archivo · página · sección · etiqueta (Tabla N / Fig. N)`.
- Las secciones se detectan con encabezados (Abstract, Methods, Results, Discussion…). Las referencias y los agradecimientos se excluyen.
- Los PDFs de `supplements/` se leen igual y se citan con su propia ruta (por ejemplo, `supplements/correction.pdf p.1`).

## 3. Cómo revisa los datos y el código (`paperaudit/data_index.py`)
- CSV/XLSX/XLS: se detecta la fila de encabezado real (los suplementos suelen traer un título arriba) y cada número se indexa como **celda exacta** (`archivo [hoja] fila N, columna 'X'`).
- **Valores recalculados:** porcentajes desde fracciones `k/n`, tasas `casos/en riesgo` por fila y en total, conteos y porcentajes por categoría, número de filas, sumas, medias y medianas.
- **Forense en datos:** `k/n` contra la columna de % vecina, estimado dentro de `[lower, upper]`, p-valores en [0,1] y frecuencias de un grupo que deben sumar 1.
- **Código:** se inventaría; los `.py` se compilan para validar sintaxis. **No se ejecuta código no confiable**, y el dossier lo dice explícitamente ("could not be run"). Los `.rda` se leen con `pyreadr` si está instalado.

## 4. Cómo verifica los claims (`paperaudit/audit.py`, `forensics.py`)
1. **Claims**: oraciones del abstract (o de la primera página si el abstract no tiene encabezado, como en *Science*) puntuadas por verbos de hallazgo y por cantidad de números. Se filtran afiliaciones, pies de página y copyright.
2. Para cada número no trivial del claim (se excluyen años, enteros ≤10 y números pegados a letras como "13A4"):
   - **Datos**: coincidencia dentro del redondeo reportado (0.534 → ±0.0005; 35% → también 0.35), y **además** con superposición de palabras entre el claim y la fila o columna, para no aceptar un número que coincide por azar.
   - **Paper**: el mismo número en una Tabla, Figura o Resultados (quitando antes las citas bibliográficas "(13, 14)").
3. **Detectores forenses** sobre todo el texto: statcheck con tolerancia de redondeo, Z recalculado desde `a ± s`, `k de n (p%)` y estimado dentro de su IC 95%.
4. **Veredicto**
   - `Contradicted`: el claim tiene ligado un problema forense de severidad alta.
   - `Verified`: todos sus números se reproducen (confianza *alta* si vienen de los datos, *media* si solo vienen de tablas del paper).
   - `Cannot be assessed`: faltan datos, o el claim es cualitativo. En ese caso se cita el pasaje más relevante (BM25), pero sin afirmar que lo verifica.
5. **Guardia de citas**: antes de escribir, cada cita de texto se vuelve a buscar literalmente en la página indicada y cada celda se vuelve a leer. Lo que no aparece se elimina. Si un claim se queda sin evidencia, se degrada a *Cannot be assessed*.

## 4b. Capacidades avanzadas (`paperaudit/advanced.py`, `annotate.py`)
- **Tablas del PDF como celdas** (PyMuPDF `find_tables`, solo en páginas con leyenda "Table N"): cada número queda citable por tabla, fila y columna; se revisan los `k/n` contra su porcentaje.
- **Re-análisis desde conteos:**
  - grupos con `<grupo>_frequency` + `<grupo>_n|chromosomes` → tabla 2×2 por fila, χ² y OR contra el primer grupo;
  - `casos / en riesgo` en grupos ordenados → χ² de homogeneidad y tendencia de Cochran-Armitage;
  - `frecuencia ± valor` con n → se comprueba si el ± es el error estándar binomial (n o 2n alelos).
- **Figuras (`paperaudit/figures.py`):** índice de leyendas (Fig./Table N) con página, recuadro y paneles; detecta paneles citados que no aparecen en la leyenda y figuras citadas sin leyenda (excluye suplementos y Extended Data); enlaza cada afirmación con las figuras que cita.
- **GRIM:** "mean X ± SD … n = N" con N pequeño → ¿existe una suma entera que dé esa media?
- **Crossref (`--online`):** con el DOI del README o del PDF, consulta `updated-by` para detectar correcciones y retractaciones que no venían en la carpeta.
- **Objetos R:** `.rda/.rds` se leen con pyreadr; si hay columnas *Gene* + *Sample*, se recalcula la frecuencia de alteración por gen.
- **Código de los autores (`--run-code`):** se ejecuta en una copia temporal, sin variables de proxy ni credenciales y con límite de 60 s. Los números que imprime se indexan como evidencia.
- **Paper anotado:** cada afirmación, número, evidencia y problema se ubica en el PDF con coordenadas (búsqueda por trozos de 4–6 palabras, agrupados para descartar coincidencias lejanas). El resultado se dibuja en la interfaz y se exporta como `paper_anotado.pdf` con anotaciones nativas.

## 5. Cómo escribe el dossier (`paperaudit/report.py`)
Siete secciones fijas: Resumen (≤150 palabras) · Claims numerados · Chequeo de evidencia con citas · Chequeo de datos y código (verificado / falló / no ejecutado) · Vacíos de reporte (**problemas documentados** separados de **información faltante**) · Preguntas para los autores · Recomendación con confianza.

La **recomendación** sigue reglas explícitas. ≥2 claims contradichos, o 1 contradicho con varios problemas graves → *Major revision*. Problemas o fe de erratas sin contradicción → *Minor revision*. Todo verificado → *Accept*. La **confianza** es la fracción de claims que se pudo comprobar.

Se generan además un **árbol de evidencia** (vis-network embebido, funciona offline) y el **resumen de la colección**: entidades y cohortes compartidas, claims de distintos papers sobre lo mismo y evidencia faltante.

## 6. Por qué así (decisiones)
| Decisión | Motivo |
|---|---|
| Sin LLM en el camino crítico | Costo $0, velocidad, reproducibilidad exacta y cero alucinaciones de citas |
| Coincidencia por contexto, no solo por valor | Un número que "aparece" en algún lado no prueba nada (misatribución) |
| *Cannot be assessed* por defecto | La rúbrica premia no adivinar; afirmar sin evidencia es peor que abstenerse |
| No ejecutar código ajeno | Seguridad; el dossier declara qué no se ejecutó y por qué |
| Fallar con gracia | Un paper sin dossier vale 0; si algo falla, igual se emite un dossier que explica el error |

## 7. Limitaciones
- PDFs escaneados con mal OCR (β → "13", ± → "t") afectan la extracción; ver `failure_case.md`.
- Las tablas dentro del PDF se leen como texto, no como celdas.
- Los claims cualitativos ("ApoE se une con alta avidez") quedan como *Cannot be assessed*; un LLM opcional podría razonar sobre ellos, siempre detrás de la misma guardia de citas.
