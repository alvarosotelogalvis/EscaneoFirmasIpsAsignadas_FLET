"""Histórico de KPIs del informe mensual, compartido en SharePoint (historial_kpis_app.json).

Sirve para comparar contra meses anteriores (p. ej. el delta de "Buen estado" de la vista de
equipos, o los 3 últimos meses de la vista de reglas IPS). **Separado por cliente** (el que elige el
usuario en el módulo): las comparaciones solo usan meses del mismo cliente y generar con un cliente
nunca toca los datos de otro. Formato (versión 3):

    {
      "version": 3,
      "clients": {
        "bancolombia": {                      # client_key(nombre): sin mayúsculas ni espacios extra
          "name": "Bancolombia",
          "months": {
            "2026-08": {
              "equipos":   {"fecha_inicio": "...", "fecha_fin": "...", "fecha_generacion": "...", "data": {...}},
              "licencias": {...}
            }
          }
        }
      }
    }

La versión 2 (sin clientes, `{"version": 2, "months": {...}}`) se migra al leerla: todos esos meses
son de Bancolombia (`LEGACY_CLIENT`), igual que el historial del portal original. Una versión
anterior de la app que lea el formato 3 lo rechaza en vez de pisarlo.

Diferencias intencionales con el historial del portal original (services/historico/), que tenía
varios problemas:
- Hay **un solo registro por mes y tipo de KPI**: regenerar una vista reemplaza su registro en vez
  de agregar uno más (el original hacía append en cada generación, sin límite).
- La lectura siempre filtra por tipo (el original tomaba "el último registro del mes" o "el de
  mayor rango", que podía ser de otro tipo y dejar el delta/donut vacío).
- El mes de un registro es siempre el de **fecha_fin** del periodo (el original guardaba por
  fecha de inicio pero leía por fecha de fin).

**Histórico compartido**: el archivo se lee y escribe en la carpeta compartida de la app
(`settings.HISTORY_PATH`, con src/services/app_store.py), para que cualquier compañero que
genere el informe lea y escriba los mismos datos: si no se puede leer se levanta
`HistoryUnavailable` en vez de tratarlo como vacío, y cada escritura se aplica sobre la última
versión (si otro guardó entretanto, se vuelve a leer). La primera vez que no existe se crea solo
(`ensure`), con el histórico local que tenía la app antes (cache/informe_mensual/) y el del portal
(`import_legacy`).
"""

import json
from datetime import date, datetime
from pathlib import Path

from src.services import app_store, shared_store
from src.services.monthly.settings import HISTORY_PATH, LEGACY_HISTORY_PATH
from src.services.shared_store import SharedFileUnavailable, client_key
from src.utils.paths import kpi_history_file as local_history_file

_META_KEYS = {"fecha_inicio", "fecha_fin", "fecha_generacion"}
VERSION = 3
# Cliente de los históricos sin clientes: el v2 de la app y el historial del portal original.
LEGACY_CLIENT = "Bancolombia"
_WHAT = "el histórico de KPIs"

# No se pudo leer o escribir el histórico compartido; el mensaje es para el usuario.
HistoryUnavailable = SharedFileUnavailable


def month_key(day: date) -> str:
    return day.strftime("%Y-%m")


def location() -> str:
    """Dónde vive el histórico, para mostrarlo en la UI."""
    return app_store.label(HISTORY_PATH)


def _validate(data) -> dict:
    """Valida y migra a v3 lo leído (v2 -> v3, con esos meses en LEGACY_CLIENT)."""
    valid = isinstance(data, dict) and (isinstance(data.get("clients"), dict) or isinstance(data.get("months"), dict))
    if not valid:
        raise HistoryUnavailable(f"El histórico de KPIs ({location()}) no tiene el formato esperado.")
    if isinstance(data.get("clients"), dict):
        return data
    return {
        "version": VERSION,
        "clients": {client_key(LEGACY_CLIENT): {"name": LEGACY_CLIENT, "months": data.get("months", {})}},
    }


def _client_months(history: dict, client: str, create: bool = False) -> dict:
    clients = history["clients"]
    key = client_key(client)
    if key not in clients:
        if not create:
            return {}
        clients[key] = {"name": client, "months": {}}
    return clients[key]["months"]


def _merge_legacy(history: dict, legacy: dict) -> int:
    """Agrega a `history` (en LEGACY_CLIENT) los registros del historial del portal original
    ({mes: [evento, ...]}, cada evento con un solo tipo de KPI) que aún no estén. Entre varios eventos
    del mismo mes y tipo se queda con el de mayor rango de fechas y, a igualdad, el generado más
    tarde. Devuelve cuántos registros (mes+tipo) agregó."""
    if not isinstance(legacy, dict) or "months" in legacy or "clients" in legacy:
        raise ValueError("El archivo no tiene el formato del historial del portal original.")

    best: dict[tuple[str, str], dict] = {}
    for events in legacy.values():
        if not isinstance(events, list):
            continue
        for event in events:
            try:
                start = date.fromisoformat(event["fecha_inicio"])
                end = date.fromisoformat(event["fecha_fin"])
            except (KeyError, TypeError, ValueError):
                continue
            generated = event.get("fecha_generacion", "")
            for kind, payload in event.items():
                if kind in _META_KEYS:
                    continue
                key = (month_key(end), kind)
                candidate = {
                    "fecha_inicio": start.isoformat(),
                    "fecha_fin": end.isoformat(),
                    "fecha_generacion": generated,
                    "data": payload,
                    "_rank": ((end - start).days, generated),
                }
                if key not in best or candidate["_rank"] > best[key]["_rank"]:
                    best[key] = candidate

    months = _client_months(history, LEGACY_CLIENT, create=True)
    imported = 0
    for (month, kind), entry in best.items():
        month_entries = months.setdefault(month, {})
        if kind in month_entries:
            continue
        month_entries[kind] = {k: v for k, v in entry.items() if k != "_rank"}
        imported += 1
    return imported


def ensure() -> bool:
    """Crea el histórico compartido si aún no existe (con el local anterior de la app y el del
    portal). Devuelve True si lo creó."""
    if app_store.exists(HISTORY_PATH):
        return False
    local = local_history_file()
    initial = _validate(json.loads(local.read_text(encoding="utf-8"))) if local.exists() else {"version": VERSION, "clients": {}}
    legacy = shared_store.read_json(LEGACY_HISTORY_PATH, "el histórico del portal anterior")
    if legacy is not None:
        _merge_legacy(initial, legacy)  # solo agrega lo que falte: lo generado con la app gana
    created = []

    def mutate(data):
        if data is not None:  # otro compañero lo creó entretanto: no se toca
            return None
        created.append(True)
        return initial

    app_store.update_json(HISTORY_PATH, _WHAT, mutate)
    return bool(created)


def _load() -> dict:
    data = app_store.read_json(HISTORY_PATH, _WHAT)
    if data is None:
        ensure()
        data = app_store.read_json(HISTORY_PATH, _WHAT)
    return _validate(data)


def record(kind: str, start: date, end: date, data: dict, *, client: str) -> None:
    """Guarda (o reemplaza) el KPI `kind` del mes de `end` para `client`."""
    if not client:
        raise ValueError("No se puede guardar el KPI en el histórico sin un cliente.")
    entry = {
        "fecha_inicio": start.isoformat(),
        "fecha_fin": end.isoformat(),
        "fecha_generacion": datetime.now().isoformat(timespec="seconds"),
        "data": data,
    }

    def mutate(current):
        history = _validate(current) if current is not None else {"version": VERSION, "clients": {}}
        _client_months(history, client, create=True).setdefault(month_key(end), {})[kind] = entry
        return history

    app_store.update_json(HISTORY_PATH, _WHAT, mutate)


def correct(kind: str, month: str, data: dict, changes: list[str], *, client: str) -> None:
    """Corrige a mano el KPI `kind` ya guardado de un mes anterior de `client` (desde la revisión
    de otro mes). Conserva su periodo, deja el primer cálculo en `calculado` y acumula `cambios`,
    igual que una vista editada al generarse (ver review.history_data)."""
    if not client:
        raise ValueError("No se puede corregir el histórico sin un cliente.")

    def mutate(current):
        history = _validate(current) if current is not None else {"version": VERSION, "clients": {}}
        entry = _client_months(history, client).get(month, {}).get(kind)
        if entry is None:
            raise ValueError(f"No hay registro de '{kind}' en {month} para {client}: no se puede corregir.")
        old = entry["data"]
        calculated = old.get("calculado") or {k: v for k, v in old.items() if k not in ("editado", "calculado", "cambios")}
        entry["data"] = {**data, "editado": True, "calculado": calculated, "cambios": old.get("cambios", []) + changes}
        entry["fecha_edicion"] = datetime.now().isoformat(timespec="seconds")
        return history

    app_store.update_json(HISTORY_PATH, _WHAT, mutate)


def get(month: str, kind: str, *, client: str) -> dict | None:
    entry = _client_months(_load(), client).get(month, {}).get(kind)
    return entry["data"] if entry else None


def previous(month: str, kind: str, *, client: str) -> tuple[str, dict] | None:
    """El registro de `kind` de `client` más reciente estrictamente anterior a `month` (no tiene
    que ser el mes inmediatamente anterior: si un mes no se generó, se compara contra el último que sí)."""
    months = _client_months(_load(), client)
    earlier = sorted(m for m in months if m < month and kind in months[m])
    if not earlier:
        return None
    last = earlier[-1]
    return last, months[last][kind]["data"]


def last_months(kind: str, n: int, up_to: str, *, client: str) -> list[tuple[str, dict]]:
    """Hasta `n` meses de `client` con registro de `kind`, terminando en `up_to` (incluido), en orden cronológico."""
    months = _client_months(_load(), client)
    selected = sorted(m for m in months if m <= up_to and kind in months[m])[-n:]
    return [(m, months[m][kind]["data"]) for m in selected]


def client_months(client: str) -> dict:
    """{mes: {kind: registro}} de `client` (para mostrar el histórico en la app)."""
    return _client_months(_load(), client)


def months_count(client: str) -> int:
    """Meses con algún KPI de `client`."""
    return len(client_months(client))


def import_legacy(path: str | Path) -> int:
    """Importa un historial_kpis.json del portal Flask original (archivo elegido por el usuario) en
    el cliente `LEGACY_CLIENT`: el portal solo hacía el informe de Bancolombia. No pisa registros que
    ya existan. Devuelve cuántos registros (mes+tipo) se importaron."""
    legacy = json.loads(Path(path).read_text(encoding="utf-8"))
    imported = []

    def mutate(current):
        history = _validate(current) if current is not None else {"version": VERSION, "clients": {}}
        imported.clear()
        imported.append(_merge_legacy(history, legacy))
        return history if imported[0] else None

    app_store.update_json(HISTORY_PATH, _WHAT, mutate)
    return imported[0]
