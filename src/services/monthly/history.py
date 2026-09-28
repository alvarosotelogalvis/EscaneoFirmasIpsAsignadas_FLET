"""Histórico de KPIs del informe mensual (cache/informe_mensual/historial_kpis.json).

Sirve para comparar contra meses anteriores (p. ej. el delta de "Buen estado" de la vista de
equipos, o los 3 últimos meses de la vista de reglas IPS). Formato:

    {
      "version": 2,
      "months": {
        "2026-08": {
          "equipos":   {"fecha_inicio": "...", "fecha_fin": "...", "fecha_generacion": "...", "data": {...}},
          "licencias": {...}
        }
      }
    }

Diferencias intencionales con el historial del portal original (services/historico/), que tenía
varios problemas:
- Hay **un solo registro por mes y tipo de KPI**: regenerar una vista reemplaza su registro en vez
  de agregar uno más (el original hacía append en cada generación, sin límite).
- La lectura siempre filtra por tipo (el original tomaba "el último registro del mes" o "el de
  mayor rango", que podía ser de otro tipo y dejar el delta/donut vacío).
- El mes de un registro es siempre el de **fecha_fin** del periodo (el original guardaba por
  fecha de inicio pero leía por fecha de fin).

`import_legacy` trae el historial_kpis.json del portal original para no perder los meses previos.
"""

import json
from datetime import date, datetime
from pathlib import Path

from src.utils.paths import kpi_history_file

_META_KEYS = {"fecha_inicio", "fecha_fin", "fecha_generacion"}


def month_key(day: date) -> str:
    return day.strftime("%Y-%m")


def _load() -> dict:
    path = kpi_history_file()
    if not path.exists():
        return {"version": 2, "months": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {"version": 2, "months": {}}
    data.setdefault("months", {})
    return data


def _save(data: dict) -> None:
    kpi_history_file().write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def record(kind: str, start: date, end: date, data: dict) -> None:
    """Guarda (o reemplaza) el KPI `kind` del mes de `end`."""
    history = _load()
    history["months"].setdefault(month_key(end), {})[kind] = {
        "fecha_inicio": start.isoformat(),
        "fecha_fin": end.isoformat(),
        "fecha_generacion": datetime.now().isoformat(timespec="seconds"),
        "data": data,
    }
    _save(history)


def get(month: str, kind: str) -> dict | None:
    entry = _load()["months"].get(month, {}).get(kind)
    return entry["data"] if entry else None


def previous(month: str, kind: str) -> tuple[str, dict] | None:
    """El registro de `kind` más reciente estrictamente anterior a `month` (no tiene que ser el
    mes inmediatamente anterior: si un mes no se generó, se compara contra el último que sí)."""
    months = _load()["months"]
    earlier = sorted(m for m in months if m < month and kind in months[m])
    if not earlier:
        return None
    last = earlier[-1]
    return last, months[last][kind]["data"]


def last_months(kind: str, n: int, up_to: str) -> list[tuple[str, dict]]:
    """Hasta `n` meses con registro de `kind`, terminando en `up_to` (incluido), en orden cronológico."""
    months = _load()["months"]
    selected = sorted(m for m in months if m <= up_to and kind in months[m])[-n:]
    return [(m, months[m][kind]["data"]) for m in selected]


def months_count() -> int:
    return len(_load()["months"])


def import_legacy(path: str | Path) -> int:
    """Importa el historial_kpis.json del portal Flask original ({mes: [evento, ...]}, cada evento
    con un solo tipo de KPI). No pisa registros que ya existan en el histórico actual. Entre
    varios eventos del mismo mes y tipo se queda con el de mayor rango de fechas y, a igualdad,
    el generado más tarde. Devuelve cuántos registros (mes+tipo) se importaron."""
    legacy = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(legacy, dict) or "months" in legacy:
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

    history = _load()
    imported = 0
    for (month, kind), entry in best.items():
        month_entries = history["months"].setdefault(month, {})
        if kind in month_entries:
            continue
        entry.pop("_rank")
        month_entries[kind] = entry
        imported += 1
    _save(history)
    return imported
