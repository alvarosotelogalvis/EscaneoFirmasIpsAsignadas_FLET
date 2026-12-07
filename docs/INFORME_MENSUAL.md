# Informe mensual — plan de migración y avance

Migración, vista por vista, del informe mensual SWP del antiguo portal Flask
(`../ProyMejorasReporteBC/ProyNuevoInformeMensualSWP`) al módulo **Informe mensual** de esta app.
El portal original es solo referencia: no se importa ni se modifica.

Cómo funciona el módulo (carga del checklist, histórico, plantillas): ver la sección
"Informe mensual" de [CLAUDE.md](../CLAUDE.md) y de [README.md](../README.md).

## Dónde vamos (2026-10-03) — leer primero al retomar

**Estado de git**
- `master` (`f97e2c2`): 7 vistas del portal, revisión de datos, histórico compartido.
- `informe-vistas-9-11` (sin merge): vistas 9, 10 y 11, datos de Trend Micro solo del día, cliente
  elegido en el informe, histórico por cliente, histórico de Vuln. Management, todo lo compartido
  directo en SharePoint vía Graph y aviso de permisos de la API key (`1d58781`, `04e5d88`).
- `datos-trend-explorador` (sale de la anterior, **sin commit**): caché del día por cliente
  (`trend_cache.py`: equipos, reglas, grupos) usado por Vuln. Management e informe mensual, y el
  módulo nuevo **Datos de Trend Micro** (`trend_explorer.py`, `trend_explorer_view.py`): tablas con
  filtros, búsqueda en todos los campos, detalle con relaciones y exportación a Excel eligiendo
  campos. Probado con scripts y datos reales; falta verlo en la app.
  También (2026-12-07, sin commit): **checklist local elegido por cliente** en vez de leerlo de
  SharePoint (`checklist_loader.load_checklist(path)`, diálogo al elegir cliente en
  `monthly_report_view.py`). Probado el cargador con un Excel sintético; falta verlo en la app con
  el checklist real.

**Siguientes pasos, en orden**
1. El usuario prueba en la app: el módulo Datos de Trend Micro, cargar un CSV dos veces en Vuln.
   Management (la segunda vez debe preguntar en vez de descargar equipos) y lo de
   `informe-vistas-9-11` (cliente en el informe, Ver histórico, una asignación de una fila).
2. Commit en `datos-trend-explorador`.
3. Tarjeta "Reglas IPS" de Vuln. Management quedaba gris al cargar el CSV: los `stat_tile`
   (`expand=True`) estaban en un `Row(wrap=True)`, que Flutter no dibuja. Corregido (filas de 2,
   sin commit); el usuario debe confirmarlo en la app.
4. Merge fast-forward de ambas ramas a `master`. Al distribuir: el histórico pasa a formato v3 al
   primer guardado y las versiones anteriores dejan de generar vistas; actualizar a todos a la vez.
5. Vistas 1 (Logros) y 12 (Riesgos): texto libre, primero acordar con el usuario cómo se escribe.
6. Menores: confirmar que la API devuelve `assignedRuleIDs` al asignar; pasar los reportes del
   Gestor a la descarga paginada de equipos.

**Forma de trabajo acordada con el usuario**
- Una vista por fase, en una rama: implementar, probar con el checklist real, mostrar resultados y
  captura, y hacer commit solo cuando el usuario la apruebe. Al final, un solo merge fast-forward a
  `master`.
- Cada vista nueva se hace revisable desde el inicio: `prepare`/`render`, registrada en `catalog.py`
  con `_ported`.
- **Probar sin tocar el histórico compartido.** En los scripts de prueba, redirigir
  `history.HISTORY_PATH` (y `vuln_history.HISTORY_PATH` / `CSV_DIR`) a una subcarpeta de prueba en
  SharePoint (p. ej. `data/historico/_prueba_app`) y borrarla al terminar. Si no, se escribe en el
  archivo real (pasó una vez y se limpió).
- Para revisar el HTML: Edge sin ventana (`msedge --headless=new --screenshot=...`). Las plantillas
  originales suelen tener detalles de CSS que hay que corregir.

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
| 7 | 3 · Estado consola – Reglas IPS | ✅ Hecha | `b59e722` |
| 8 | 9 · Top 5 reglas IPS con más eventos (sin código en el portal) | 🧪 Hecha, en prueba del usuario | sin commit (rama `informe-vistas-9-11`) |
| 9 | 10 · Top equipos con más intentos (sin código en el portal) | ⏳ Siguiente | — |
| 10 | 11 · CVEs con más intentos (sin código en el portal) | Pendiente | — |
| 11 | 1 · Logros y temas de interés (texto libre) | Pendiente | — |
| 12 | 12 · Riesgos relevantes (texto libre o mixto) | Pendiente | — |
| — | Revisión de datos en todas las vistas + histórico compartido en SharePoint | ✅ Hecha | `870a471`, `c8f5ae0`, `f97e2c2` |

Para portar una vista:
1. Crear `src/services/monthly/views/<vista>.py` con `TEMPLATE`, `prepare(checklist, inicio, fin,
   cliente) -> ViewReview` y `render(review, inicio, fin) -> html`, que guarda el KPI con
   `history.record(..., client=review.client)`. El builder sin revisión lo arma `catalog._ported`.
2. Registrarla en `src/services/monthly/catalog.py` con `_ported(...)`.

Con eso aparece en la UI con el botón "Generar" y el ícono ✎.

## Decisiones tomadas

- **Plantillas HTML reutilizadas tal cual** (opción B): copiadas a `assets/informe_mensual/plantillas/`;
  cada vista genera un HTML en `output/informe_mensual/` y lo abre en el navegador. Más adelante se
  pueden rehacer nativas en Flet las que se quieran ver dentro de la app.
- **Históricos directo en SharePoint vía Graph** (decisión del usuario, 2026-10-03: la
  información compartida debe estar centralizada). La app ya tenía `Sites.ReadWrite.All` en Azure.
- **Checklist local, elegido por cliente** (decisión del usuario, 2026-12-07; reemplaza la lectura
  desde SharePoint): varios ingenieros usan la app con clientes y procesos distintos, cada uno con
  su checklist, y nadie debe tener que subirlo cada mes. Al elegir el cliente se ofrece el último
  archivo usado para él o elegir otro; sin checklist del cliente elegido no se genera ninguna vista.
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
  - Si SharePoint no responde o el archivo no se puede leer, la app avisa y no genera vistas que
    escriban KPIs, en vez de trabajar con un histórico vacío. Si dos compañeros guardan a la vez,
    el segundo vuelve a leer y aplica su cambio sobre lo nuevo (eTag + If-Match).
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
  - Salen de `src/services/monthly/trend_data.py::get_snapshot(cliente)`, con **el cliente que el
    usuario elige en el módulo** (decisión del usuario, 2026-10-03; antes era fijo "Bancolombia").
    Ninguna vista se genera sin cliente. La consola de Bancolombia incluye todas las filiales: hay
    equipos `*.bancoagricola.com`, que son de BAES.
  - El histórico de KPIs está **separado por cliente** (formato v3): las comparaciones solo usan
    meses del mismo cliente. Lo que había (v2 y el portal) quedó en Bancolombia.
  - **Siempre datos del día de ejecución, nunca de días anteriores** (decisión del usuario,
    2026-10-03). Aplica a las vistas 3, 4, 9 y 11 (`ReportView.trend`):
    - Sin datos de hoy, se consulta la API sin preguntar.
    - Con datos de hoy, antes de generar la app pregunta si usarlos ("Usar los de las HH:MM") o
      consultar de nuevo.
  - Reglas: del caché `cache/rules_Bancolombia.json` solo si se descargó hoy (también lo actualiza
    el paso 1 del Gestor). Si no, se descarga. También se descarga si los equipos tienen reglas que
    el caché no conoce.
  - Equipos: `fetch_computers_ips`, la descarga paginada de Vuln. Management, que tarda unos 20 s.
    Se guardan solo en memoria y valen durante el día.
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

- **Top 5 reglas con más eventos** (fase 8, vista 9; el portal tenía la plantilla pero no el código):
  - Cuenta los eventos de `dbIntrusion` del periodo por motivo (columna Reason), solo de Bancolombia,
    BAES y BAM. La lectura es común a las vistas 9–11: `views/intrusion_common.py`.
  - **Los eventos genéricos del motor IPS cuentan como un motivo más** (decisión del usuario). Llevan
    ID "Genérico" y una descripción en español. "Invalid Traversal" o "URI Path Depth Exceeded" son
    la mayoría: jun y jul-2026 no tuvieron ningún evento de una regla numerada.
  - La descripción de una regla es la del catálogo de Trend Micro, en inglés y recortada a 160
    caracteres (decisión del usuario); se puede reescribir en la revisión. El catálogo es el de hoy (caché
    del día o descarga), sin descargar equipos (`trend_data.get_rules_catalog`).
  - El % es sobre el total de eventos del periodo, que también se puede corregir. Hay 5 motivos de
    reserva.
  - Se corrigió el CSS de la plantilla, que cortaba el contenido de las tarjetas.
  - Guarda `top5_eventos_ips` en el histórico.

- **Top 5 equipos con más intentos** (fase 9, vista 10; el portal tenía la plantilla pero no el código):
  - Cuenta los eventos de `dbIntrusion` del periodo por equipo (columna Maquina, nombre corto) dentro
    de cada filial. Un bloque por filial: hostname, IP y eventos.
  - La plantilla traía 4 bloques de ejemplo ("Banca Digital", "Retail"...): se reemplaza el grid por
    uno de 3 columnas con `FILIALES`. Una filial sin eventos muestra un aviso; una con menos de 5
    equipos muestra los que tenga.
  - **La IP sale de dbComputer** ("Last IP Used" de la última foto hasta el fin del periodo), cruzando
    por nombre corto. No de dbIntrusion: según la dirección del tráfico el equipo es origen o
    destino, y Excel convirtió algunas IPs en números. En ago-2026 cruzaron todos los equipos.
  - Revisión: una tabla por filial con 5 equipos de reserva; se puede quitar un equipo o corregir
    hostname, IP o eventos.
  - Guarda `top_equipos_intentos` en el histórico (el top 5 de cada filial).

- **Top 3 CVE con más intentos** (fase 10, vista 11; el portal tenía la plantilla pero no el código):
  - Cuenta los eventos de `dbIntrusion` del periodo por CVE dentro de cada filial. El CVE y la
    severidad salen del catálogo de reglas (`get_rules_catalog`, campos `CVE` y `severity`), cruzando
    el identifier de Reason.
  - **Los eventos genéricos no cuentan**: no tienen regla ni CVE. Jul-2026 sale sin CVE en las 3
    filiales, y cada filial sin CVE muestra un aviso.
  - Una regla puede cubrir varios CVE (p. ej. 1005604): su evento suma a cada CVE, pero el total de
    la filial cuenta eventos.
  - Se reemplaza `const DATA` del script y se agregan `TOTALS` (total por filial) y `RULES` (regla
    que detectó cada CVE, en lugar del adorno "sparkline"). La barra de búsqueda y orden se oculta.
    Las filiales van una debajo de otra. Se corrigió la etiqueta "Critica" (sin tilde).
  - Revisión: una tabla por filial (CVE, severidad, intentos, regla; 3 de reserva) y el total de
    intentos por filial.
  - Guarda `top_cves_intentos` en el histórico.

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
| 9 · Top 5 con más eventos | ID, nombre, descripción, eventos; quitar motivos; total del periodo | % y barra de cada tarjeta, orden. 5 motivos de reserva |

## Pendientes

Ver "Dónde vamos" al inicio.
