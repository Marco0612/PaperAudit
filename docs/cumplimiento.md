# Cumplimiento de los requisitos del AI Robotix Hackathon

Estado: ✅ cumplido · 🟡 cumplido en parte (con la limitación explicada) · ⏳ pendiente de la entrega

## Qué debe hacer el sistema (Overview)
| Requisito | Estado | Cómo |
|---|---|---|
| Revisar cada paper (métodos, resultados, figuras, tablas, suplementos) | 🟡 | Lee el texto del paper y los suplementos, las tablas del PDF como celdas y las figuras (leyenda, página, recuadro, paneles y referencias cruzadas; las afirmaciones que citan una figura se enlazan a ella). **No interpreta el contenido gráfico de las figuras.** |
| Revisar datos y código; ver si reproducen los resultados | ✅ | CSV/XLSX/XLS/RDA indexados celda por celda; recálculo de %, tasas, conteos y totales; re-análisis χ²/OR/tendencia; código validado y, con `--run-code`, ejecutado aislado. |
| Rastrear cada hallazgo: ID del paper + ubicación exacta | ✅ | Cada evidencia lleva `paper_id/archivo p.N, sección/Tabla/Fig.` o `archivo [hoja] fila N, columna X`, además de coordenadas en el PDF. Guardia de citas: 0 citas sin fuente. |
| Un dossier por paper + resumen de la colección | ✅ | `outputs/<paper>/dossier.{md,json,html}` + `outputs/collection_summary.md`. |
| Dossier: resumen ≤150 palabras | ✅ | Sección 1 (recortado a 150 palabras). |
| Dossier: afirmaciones principales numeradas | ✅ | Sección 2. |
| Dossier: veredicto Verified / Contradicted / Cannot be assessed con citas | ✅ | Sección 3. |
| Dossier: chequeo de datos y código (verificado / falló / no se pudo correr) | ✅ | Sección 4, con re-análisis. |
| Dossier: vacíos de reporte (problemas separados de información faltante) | ✅ | Sección 5, en dos listas separadas. |
| Dossier: preguntas para los autores | ✅ | Sección 6. |
| Dossier: recomendación con nivel de confianza | ✅ | Sección 7 (Accept / Minor / Major / Reject + Alta/Media/Baja). |
| Resumen de colección: hallazgos en conflicto, datos compartidos, evidencia necesaria | 🟡 | Las tres partes están. La detección de conflictos es por entidades compartidas (p. ej., Alzheimer/amiloide); no compara automáticamente valores numéricos entre papers. |
| Funcionar con papers de cualquier área | ✅ | Nada está hecho a medida de los 5 papers; las reglas son genéricas. |
| "Cannot be assessed" cuando falta evidencia, sin inventar | ✅ | Regla por defecto + guardia de citas. |

## Entregables
| Requisito | Estado |
|---|---|
| Repositorio público en GitHub con código e instrucciones claras | ⏳ el código y el README están listos; falta subirlo |
| Documento del proyecto (cómo lee, revisa datos/figuras/código y escribe el dossier) | ✅ `README.md` + `docs/project_document.md` |
| Un fallo documentado y por qué ocurrió | ✅ `docs/failure_case.md` (OCR β→13; coincidencias por azar) |
| Detalles de ejecución: modelos y versiones, proveedores de API, tiempo y costo por colección | ✅ `docs/run_details.md` |
| Video que explique la solución | ⏳ en montaje (motion graphics + tu voz) |
| Writeup en Kaggle antes del cierre (11:59 PM hora RD) | ⏳ |

## Reglas
| Regla | Estado |
|---|---|
| Una sola entrega (un Writeup) por participante | ⏳ |
| Declarar modelos, versiones y proveedores de API | ✅ Ninguno (sistema determinista); Crossref opcional |
| Sin API keys en el código; leerlas de variables de entorno | ✅ No hay keys |
| Reportar tiempo y costo por paper | ✅ |
| Dar crédito a código, modelos y datos reutilizados | ✅ Sección "Créditos" del README |
| No editar a mano la salida del sistema | ✅ Las salidas se generan con `run.py` |
| No subir datos confidenciales ni información personal | ✅ Los papers no se suben (`.gitignore`) |

## Rúbrica (100 pts)
| Criterio | Cómo apunta PaperAudit |
|---|---|
| Calidad de revisión (30) | Rehace análisis desde los datos (χ², OR, tendencia, %, tasas); forense (statcheck, Z, IC, GRIM, k/n); tablas del PDF; fe de erratas y Crossref. Encontró el Z no reproducible de Strittmatter 1993. |
| Trazabilidad (25) | Cada evidencia con ubicación exacta + coordenadas; guardia de citas (100% de citas comprobadas en su fuente); paper anotado en la interfaz y en PDF. |
| Juicio ante la incertidumbre (10) | "Cannot be assessed" por defecto; confianza alta/media/baja según el tipo de evidencia; la recomendación refleja la fracción comprobable. |
| Velocidad (10) | ~3 s de auditoría por paper (~5 s con PDF anotado); colección de 5 en <20 s. |
| Costo (10) | $0: sin LLM ni API de pago. |
| Reproducibilidad (10) | Un comando (`python run.py papers/`), notebook de Kaggle, Docker; determinista; nunca deja un paper sin dossier. |
| Claridad del writeup (5) | README con diagrama, decisiones, créditos y fallo documentado. |
