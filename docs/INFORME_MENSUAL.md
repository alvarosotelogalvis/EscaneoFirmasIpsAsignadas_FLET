# Informe mensual — plan de migración y avance

Migración, vista por vista, del informe mensual SWP del antiguo portal Flask
(`../ProyMejorasReporteBC/ProyNuevoInformeMensualSWP`) al módulo **Informe mensual** de esta app.
El portal original es solo referencia: no se importa ni se modifica.

Cómo funciona el módulo (carga del checklist, histórico, plantillas): ver la sección
"Informe mensual" de [CLAUDE.md](../CLAUDE.md) y de [README.md](../README.md).

## Avance

| Fase | Vista (n° de diapositiva) | Estado | Commit |
|---|---|---|---|
| 0 | Base del módulo: menú, pantalla, carga del checklist + caché, histórico, plantillas en `assets/` | ✅ Hecha | `5f32e09`, `0c9bc61` |
| 1 | 7 · Licenciamiento y alcanzabilidad | ✅ Hecha | `c8cc382` |
| 2 | 2 · Estado consola – Equipos | ✅ Hecha | `98f45a4` |
| 3 | 6 · Versiones del agente | ✅ Hecha | `a2133b8` |
| 4 | 5 · Sistemas operativos obsoletos | ✅ Hecha | `e70ccf2` |
| 5 | 8 · Intentos de intrusión | ✅ Hecha | `324bc2a` |
| 6 | 4 · Top 5 reglas IPS más asignadas | ✅ Hecha | `68f4458` |
| 7 | 3 · Estado consola – Reglas IPS | ✅ Hecha | ver `git log` |

Para portar una vista: crear `src/services/monthly/views/<vista>.py` con
`build(checklist, fecha_inicio, fecha_fin) -> html` y asignarlo como `builder=` en
`src/services/monthly/catalog.py`. Con eso la UI deja de mostrarla como "Pronto".

## Decisiones tomadas

- **Plantillas HTML reutilizadas tal cual** (opción B): copiadas a `assets/informe_mensual/plantillas/`;
  cada vista genera un HTML en `output/informe_mensual/` y lo abre en el navegador. Más adelante se
  pueden rehacer nativas en Flet las que se quieran ver dentro de la app.
- **Checklist por defecto** en la misma ruta del portal original (biblioteca de SharePoint
  sincronizada por OneDrive, armada desde `%USERPROFILE%`). "Seleccionar" permite otro archivo.
- **Leer desde SharePoint (Graph)**: casilla visible pero deshabilitada; aún no se implementa.
  Necesitará el permiso `Sites.Read.All` o `Files.Read.All` en la app de Azure (hoy solo `Mail.Send`).
- **Periodo por defecto**: mes actual completo (día 1 al último día), editable.
- **dbComputer = una foto del inventario por fecha de carga** (normalmente una al mes, día 28): las
  vistas sobre esa hoja usan solo la foto más reciente del periodo (`Table.latest_snapshot`) para no
  contar equipos dos veces. En un mes normal da lo mismo que el original.
- **Histórico de KPIs corregido**: un registro por mes y tipo, mes = mes de la fecha de fin.
- **Histórico compartido en SharePoint** (decisión del usuario: cualquier compañero puede generar el
  informe):
  - Vive en `...\PYTHON_AutInformeMensualWSPBancolombia\data\historico\historial_kpis_app.json`, junto
    al del portal, que no se modifica.
  - Se crea solo la primera vez que alguien entra al módulo: fusiona el histórico local que tenía la
    app (cache/) con el del portal.
  - Si la biblioteca no está sincronizada o el archivo no se puede leer, la app avisa y no genera
    vistas que escriban KPIs, en vez de trabajar con un histórico vacío.
  - "Importar histórico anterior" queda solo para traer otro archivo a mano.
- **Filiales en orden fijo** Bancolombia, BAES, BAM (`views/common.py::FILIALES`), que es el orden
  para el que están pensadas las posiciones de las plantillas.
- **Sin pandas ni BeautifulSoup**: pip no llega a PyPI por el proxy SSL corporativo. Se usa
  openpyxl (ya instalado) y `html_fill.py` (relleno por `id`).
- **Equipos**: delta contra el último mes del histórico con ▲ verde / ▼ naranja.
- **Intentos de intrusión** (fase 5):
  - Se cuentan todos los eventos de `dbIntrusion` del periodo, no una foto.
  - Las tarjetas son siempre Bancolombia, BAES y BAM, en orden fijo; una filial sin eventos aparece
    en 0. El original la ocultaba y ordenaba por total.
  - **Banistmo**, que también aparece en `dbIntrusion` algunos meses, **no se cuenta**, por decisión
    del usuario: la plantilla tiene colores solo para 3 tarjetas.
  - "Intentos con reset" exige Action = "Reset" exacto; "Detect Only: Reset" no cuenta.
  - El JS de la plantilla se parchea para mostrar 0.0% en vez de NaN% cuando el total es 0.
  - Dato a tener en cuenta: la gran mayoría de eventos tiene severidad "Severidad desconocida", así
    que "Críticos y altos" suele salir bajo o en 0 (p. ej. sep-2026: 0 de 513).

- **Datos de Trend Micro** (fases 6 y 7):
  - Salen de `src/services/monthly/trend_data.py::get_snapshot()`, con el cliente fijo
    **"Bancolombia"** de "Gestionar clientes" (decisión del usuario). Su consola incluye todas las
    filiales: hay equipos `*.bancoagricola.com`, que son de BAES.
  - Reglas: del caché `cache/rules_Bancolombia.json`. Se descarga si no existe, si tiene más de un
    día (la fase 7 informa el total del catálogo, que crece) o si los equipos tienen reglas que no
    están en el caché.
  - Equipos: `fetch_computers_ips`, la descarga paginada de Vuln. Management, que tarda unos 20 s.
  - Se guarda en memoria 15 min, así que generar las fases 6 y 7 seguidas descarga una sola vez.
  - Es una foto actual de la consola: el periodo solo define el mes del histórico.
- **Top 5 reglas** (fase 6):
  - Cuenta en cuántos equipos está cada regla y desempata por severidad, CVSS e ID. Los empates son
    comunes: en oct-2026 las 5 primeras tenían 3.484 y 3.483 equipos.
  - Muestra CVSS -1 como N/A.
  - Reemplaza los textos de ejemplo de la plantilla (subtítulo y pie) por la fuente real.
  - Corrige el badge "#n", que tapaba el título.
  - Guarda `top5_reglas_asignadas` en el histórico; el original no lo guardaba.
  - Como todas las vistas, el botón "Generar" exige el checklist cargado, aunque esta vista no lo use.
- **Reglas IPS** (fase 7):
  - "Usadas" = reglas distintas asignadas a al menos un equipo; "total" = reglas del catálogo. En
    oct-2026: 2.580 de 9.311 (27,7 %), en línea con lo que daba el portal (sep-2026: 2.578 de 9.311).
  - Las 3 donas son los últimos 3 meses **con registro de `reglas_ips`**, terminando en el mes del
    periodo. El original tomaba los 3 últimos meses del histórico de cualquier tipo.
  - Un mes sin registro se muestra como "Sin datos", no con los valores de ejemplo de la plantilla.
    Las etiquetas incluyen el año ("Octubre 2026").
  - Como es una foto actual, generar un mes pasado reemplaza el registro de ese mes con los datos de
    hoy. Es lo esperado al generar el informe de septiembre a comienzos de octubre.
  - Los meses anteriores salen del histórico compartido, que ya trae `reglas_ips` de 2026-05 a
    2026-09 desde el portal.

## Revisión de datos antes de generar

Al pulsar **Generar**, se abre el diálogo "Revisar datos" con los valores que mostrará la vista. Ahí
el usuario puede:
- corregir valores;
- quitar filas o volver a incluirlas;
- restaurar lo calculado, fila por fila o todo de una vez.

**Cómo está hecho:**
- **Dos pasos por vista:** `prepare(checklist, inicio, fin) -> ViewReview` y
  `render(review, inicio, fin) -> html` (`src/services/monthly/review.py`), registrados en
  `catalog.py`. `build` queda como `render(prepare(...))`.
- **Diálogo:** `src/ui/review_dialog.py`. Una vista revisable lleva el ícono ✎ en la lista del módulo.
- **Recálculo:** `render` recalcula lo derivado (porcentajes, totales, orden, deltas) a partir de los
  datos finales.
- **Histórico con lo corregido** (decisión del usuario): lo presentado es lo que queda como
  referencia, para que las comparaciones mes a mes sean consistentes. Si hubo cambios se agregan
  `"editado": true`, el cálculo original en `"calculado"` y la lista de `"cambios"`. Los cambios
  también quedan en el panel de Actividad.
- **Opcional:** la casilla "Revisar y corregir los datos antes de generar cada vista" se recuerda
  en `config/monthly_report.json` (`review_before_generate`). Sin ella, se genera directo.

Todas las vistas son revisables. Las filiales no se pueden quitar, porque las plantillas tienen
posiciones fijas para las 3.

| Vista | Qué se edita | Qué se recalcula |
|---|---|---|
| 2 · Equipos | Buen estado, en proceso (por filial) | % en buen estado, barra, delta vs. mes anterior |
| 3 · Reglas IPS | Usadas y total del mes del periodo | % de su dona; las otras 2 donas salen del histórico |
| 4 · Top 5 reglas | Nombre, severidad, CVSS, equipos; quitar reglas | Orden por equipos, color, barras. Se ofrecen 5 de reserva: al quitar una sube la siguiente |
| 5 · SO obsoletos | Nombre del SO, equipos; quitar filas | Orden y escala de la gráfica |
| 6 · Versiones del agente | Actualizados, desactualizados (por filial) | Totales y proporciones de la dona |
| 7 · Licencias | Cantidad, usadas (por filial) | % usado (degradado) |
| 8 · Intentos de intrusión | Total, críticos y altos, con reset (por filial) | % de cada tarjeta |

## Pendientes

### Después de la Fase 7
- Plantillas sin código en el original (copiadas pero sin portar): 1 Logros y temas de interés,
  9 Top 5 reglas IPS con más eventos, 10 Top equipos con más intentos, 11 CVEs con más intentos,
  12 Riesgos relevantes.
- Lectura del checklist desde SharePoint vía Graph.
