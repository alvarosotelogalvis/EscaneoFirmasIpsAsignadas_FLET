"""Histórico de KPIs del informe mensual, compartido en SharePoint (historial_kpis_app.json).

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

**Histórico compartido**: el archivo vive en la biblioteca de SharePoint sincronizada por OneDrive
(`settings.DEFAULT_HISTORY_PATH`, junto al histórico del portal), para que cualquier compañero que
genere el informe lea y escriba los mismos datos. La primera vez que no existe se crea solo
(`ensure`), fusionando el histórico local que tenía la app antes (cache/informe_mensual/) con el
del portal. Como es un archivo compartido:
- si no se puede leer (carpeta no sincronizada, JSON dañado o a medio sincronizar) se levanta
  `HistoryUnavailable` en vez de tratarlo como vacío, para no pisar los datos de todos;
- cada escritura vuelve a leer el archivo justo antes y escribe en un temporal que luego
  reemplaza al original, así no se pierde lo que otro compañero haya guardado entretanto.
"""

import json
import os
import time
from datetime import date, datetime
from pathlib import Path

from src.services.monthly.settings import LEGACY_HISTORY_PATH, MonthlyReportSettings
from src.utils.paths import kpi_history_file as local_history_file

_META_KEYS = {"fecha_inicio", "fecha_fin", "fecha_generacion"}
_WRITE_RETRIES = 5  # OneDrive puede tener el archivo bloqueado un momento mientras sincroniza


class HistoryUnavailable(ValueError):
    """No se pudo leer o escribir el histórico compartido; el mensaje es para el usuario."""


def month_key(day: date) -> str:
    return day.strftime("%Y-%m")


def history_file() -> Path:
    return Path(MonthlyReportSettings.load().effective_history_path())


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as ex:
        raise HistoryUnavailable(
            f"No se pudo leer el histórico de KPIs ({path}): {ex}. Si OneDrive lo está sincronizando, "
            "espera un momento e inténtalo de nuevo."
        ) from ex
    if not isinstance(data, dict) or not isinstance(data.get("months"), dict):
        raise HistoryUnavailable(f"El histórico de KPIs ({path}) no tiene el formato esperado.")
    return data


def _write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    for attempt in range(_WRITE_RETRIES):
        try:
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == _WRITE_RETRIES - 1:
                raise HistoryUnavailable(
                    f"No se pudo guardar el histórico de KPIs ({path}): el archivo está bloqueado, "
                    "posiblemente por la sincronización de OneDrive. Inténtalo de nuevo en un momento."
                ) from None
            time.sleep(0.5)


def ensure() -> bool:
    """Crea el histórico compartido si aún no existe (fusionando el local anterior de la app y el
    del portal). Devuelve True si lo creó."""
    path = history_file()
    if path.exists():
        return False
    if not path.parent.exists():
        raise HistoryUnavailable(
            f"No se encontró la carpeta del histórico compartido: {path.parent}. Verifica que la "
            "biblioteca de SharePoint 'Linea TrendMicro - Key_pass' esté sincronizada con OneDrive."
        )
    local = local_history_file()
    data = _read(local) if local.exists() else {"version": 2, "months": {}}
    data["version"] = 2
    _write(path, data)
    if LEGACY_HISTORY_PATH.exists():
        import_legacy(LEGACY_HISTORY_PATH)  # solo agrega lo que falte: lo generado con la app gana
    return True


def _load() -> dict:
    ensure()
    return _read(history_file())


def _save(data: dict) -> None:
    _write(history_file(), data)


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
    """Solo lee (no crea el histórico compartido si aún no existe; eso lo hace `ensure`)."""
    path = history_file()
    return len(_read(path)["months"]) if path.exists() else 0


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
