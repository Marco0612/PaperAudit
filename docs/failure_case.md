# Caso de fallo documentado

## Fallo 1 (encontrado durante el desarrollo y corregido): el OCR convirtió "β" en "13"
**Paper:** `03_Strittmatter_1993_APOE_Alzheimers/paper.pdf` (PDF escaneado de 1993)

**Claim:** “In vitro, apolipoprotein E in cerebrospinal fluid binds to synthetic **13A4** peptide…”. El original dice **βA4**; el OCR del PDF leyó la β como "13".

**Qué hizo el sistema:** tomó "13" como un número del claim, lo buscó en el paper y lo encontró en `paper.pdf p.3, Results`, dentro de la cita bibliográfica **"(13, 14)"**. Marcó el claim como **Verified**, con confianza media.

**Veredicto correcto:** *Cannot be assessed*. Es un claim cualitativo sobre afinidad de unión, y el "13" no es un dato.

**Por qué pasó**
1. El OCR corrompió un símbolo griego y lo convirtió en un dígito.
2. La búsqueda de números no distinguía un número de resultado de un número de referencia bibliográfica.
3. La guardia de citas no lo atrapó, porque la cita **sí existía** literalmente. La guardia evita citas *inventadas*, pero no citas *irrelevantes*.

**Corrección aplicada**
- Ya no se extraen números pegados a letras (`13A4`, `19q13`).
- Antes de buscar, se borran del texto las citas bibliográficas entre paréntesis `(13, 14)`.

Tras el cambio, ese claim ya no recibe evidencia falsa.

## Fallo 2 (abierto): coincidencias por azar en valores recalculados
**Paper:** mismo. **Claim C4:** "…controls was **0.16** ± 0.03…".

Entre la evidencia aparece `table_1_allele_frequencies.csv (recalculado: mediana de 'study_controls_frequency' = 0.16)`. La mediana de las tres frecuencias alélicas de los controles (0.10, 0.73, 0.16) da 0.16 **por coincidencia**. El 0.16 verdadero es la frecuencia de ε4 en la fila 4, que el sistema **también** encontró. El veredicto no cambia (el claim sale *Contradicted* por el Z), pero se cita un valor derivado sin significado.

**Por qué pasa:** el índice genera muchos valores derivados (medias, medianas, sumas), y el filtro de contexto acepta la coincidencia porque la palabra "controls" aparece en el nombre de la columna.

**Cómo se arreglaría:** dar prioridad a las celdas directas sobre los derivados cuando ambas coinciden, y generar medianas o medias solo para columnas con n ≥ 10.

## Lección
La trazabilidad tiene dos niveles. La cita tiene que **existir**, y eso ya está resuelto con la guardia. También tiene que **significar** lo que se afirma, y eso se resuelve solo en parte con el filtro de contexto. El trabajo pendiente está en el segundo nivel.
