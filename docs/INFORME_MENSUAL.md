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
| 4 | 5 · Sistemas operativos obsoletos | ✅ Hecha | ver `git log` |
| 5 | 8 · Intentos de intrusión | ⏳ Siguiente | — |
| 6 | 4 · Top 5 reglas IPS más asignadas | Pendiente | — |
| 7 | 3 · Estado consola – Reglas IPS | Pendiente | — |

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
- **Histórico de KPIs corregido**: un registro por mes y tipo, mes = mes de la fecha de fin. El
  histórico del portal anterior se trae con "Importar histórico anterior" (una vez por máquina).
- **Filiales en orden fijo** Bancolombia, BAES, BAM (`views/common.py::FILIALES`), que es el orden
  para el que están pensadas las posiciones de las plantillas.
- **Sin pandas ni BeautifulSoup**: pip no llega a PyPI por el proxy SSL corporativo. Se usa
  openpyxl (ya instalado) y `html_fill.py` (relleno por `id`).
- **Equipos**: delta contra el último mes del histórico con ▲ verde / ▼ naranja.

## Notas para las fases pendientes

### Fase 5 — Intentos de intrusión (`8ComponentesIPSV3.html`)
- Hoja `dbIntrusion`. Aquí **no** se usa una sola foto: cada fila es un evento, se cuentan todos los
  del periodo.
- Por filial: total de eventos, cuántos son Critical/High y cuántos Critical/High con Action =
  "Reset". El original reemplaza `const data = [...]` en el `<script>` de la plantilla y el texto
  "Periodo actual".
- La columna de severidad se llama `Serveridad` en el checklist real y `Severidad` en la copia de
  junio: aceptar ambos nombres.

### Fases 6 y 7 — Top 5 reglas y Estado consola – Reglas IPS
- Usan Trend Micro (reglas + computers), no el checklist. Reutilizar el caché de reglas del paso 1
  (`cache/rules_<cliente>.json`) y `TrendMicroClient.fetch_computers` del cliente Bancolombia; no
  portar `APICloudOne.py` / `init_background.py`.
- El original ignora el periodo y usa el JSON del día; el conteo es "foto actual", así que el
  periodo solo define el mes del histórico.
- Fase 7 (dona de 3 meses) lee `reglas_ips` de los últimos 3 meses del histórico; por eso va al
  final. El histórico importado ya trae 2026-06 a 2026-08.
- Las dos necesitan elegir cliente (hoy el módulo no tiene selector): decidir si se toma fijo
  "Bancolombia" o se agrega un selector.

### Después de la Fase 7
- Plantillas sin código en el original (copiadas pero sin portar): 1 Logros y temas de interés,
  9 Top 5 reglas IPS con más eventos, 10 Top equipos con más intentos, 11 CVEs con más intentos,
  12 Riesgos relevantes.
- Lectura del checklist desde SharePoint vía Graph.
