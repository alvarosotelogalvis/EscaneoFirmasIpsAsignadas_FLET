"""Histórico de Vuln. Management, en SharePoint (vía Microsoft Graph) y separado por cliente.

Vive junto al histórico de KPIs del informe mensual, en su propio directorio de la biblioteca:

    <settings.HISTORY_DIR>/vuln_management/
        historial_vuln_management.json
        csv/<cliente>/<AAAA-MM>/<AAAAMMDD_HHMMSS>_<usuario>_<nombre original>.csv

Solo se registra "Asignar" (lo único que cambia la consola del cliente):
- `start_run`, al confirmar la asignación y antes de enviar nada: sube una copia exacta del CSV
  cargado y agrega la ejecución "En curso" (fecha, usuario, cliente, archivo). Si no se puede
  guardar, la asignación no empieza: cada asignación debe quedar registrada.
- `finish_run`, al terminar (completa, cancelada o detenida): resultados de la ejecución y los
  totales del mes del cliente (reglas asignadas, equipos impactados, reglas distintas,
  vulnerabilidades cubiertas, por filial, fallos). "Ya asignada" no suma: no es una asignación nueva.

Retención (`purge_old`): los CSV de ejecuciones con más de `RETENTION_DAYS` días se borran de
SharePoint; su ejecución y los totales del mes se conservan, marcados con "csv_eliminado".

Formato del JSON:

    {"version": 1, "clients": {"bancolombia": {"name": "Bancolombia",
        "months": {"2026-10": {"ejecuciones": 2, "reglas_asignadas": 120, "fallos": 1,
                               "equipos": [...], "reglas": [...], "vulnerabilidades": [...],
                               "por_filial": {"BAM": 80, ...}}},
        "runs": [{"id": ..., "fecha": ..., "usuario": ..., "csv_original": ..., "csv": <ruta en la biblioteca>,
                  "csv_url": <enlace web>, "csv_eliminado": false, "filas": ..., "estado": ...,
                  "asignadas": ..., "ya_asignadas": ..., "errores": ..., "excel": ...}]}}}
"""

import re
from datetime import date, datetime, timedelta
from pathlib import Path

from src.services import sharepoint
from src.services import vuln_assigner as va
from src.services.monthly.settings import HISTORY_DIR
from src.services.shared_store import SharedFileUnavailable, client_key, read_json, update_json

RETENTION_DAYS = 365
MAX_NAME_CHARS = 50  # del nombre original en la copia del CSV
VERSION = 1
BASE_DIR = f"{HISTORY_DIR}/vuln_management"
HISTORY_PATH = f"{BASE_DIR}/historial_vuln_management.json"
CSV_DIR = f"{BASE_DIR}/csv"
_WHAT = "el histórico de Vuln. Management"

# Estados de una ejecución.
RUNNING = "En curso"
FINISHED = "Terminada"
CANCELLED = "Cancelada"
STOPPED = "Detenida"


def location() -> str:
    return sharepoint.label(BASE_DIR)


def _safe(text: str) -> str:
    return re.sub(r"[^\w.-]+", "_", text).strip("_") or "sin_nombre"


def _validated(data) -> dict:
    if data is None:
        return {"version": VERSION, "clients": {}}
    if not isinstance(data, dict) or not isinstance(data.get("clients"), dict):
        raise SharedFileUnavailable(f"{_WHAT.capitalize()} ({sharepoint.label(HISTORY_PATH)}) no tiene el formato esperado.")
    return data


def _client(data: dict, name: str) -> dict:
    return data["clients"].setdefault(client_key(name), {"name": name, "months": {}, "runs": []})


def start_run(client_name: str, user_email: str, csv_path: str | Path, rows: int) -> str:
    """Sube la copia del CSV y registra la ejecución "En curso". Devuelve su id."""
    now = datetime.now()
    user = user_email.split("@")[0]
    original = Path(csv_path)
    remote = (
        f"{CSV_DIR}/{_safe(client_key(client_name))[:40]}/{now:%Y-%m}/"
        f"{now:%Y%m%d_%H%M%S}_{_safe(user)[:30]}_{_safe(original.stem)[:MAX_NAME_CHARS]}{original.suffix}"
    )
    try:
        content = original.read_bytes()
    except OSError as ex:
        raise SharedFileUnavailable(f"No se pudo leer el CSV para guardarlo en el histórico: {ex}") from ex
    uploaded = sharepoint.client().upload(remote, content, create_only=True)

    run_id = f"{now:%Y%m%d_%H%M%S}_{user}"
    run = {
        "id": run_id,
        "fecha": now.isoformat(timespec="seconds"),
        "usuario": user_email,
        "cliente": client_name,
        "csv_original": original.name,
        "csv": remote,
        "csv_url": uploaded.get("webUrl", ""),
        "csv_eliminado": False,
        "filas": rows,
        "estado": RUNNING,
    }

    def mutate(data):
        data = _validated(data)
        _client(data, client_name)["runs"].append(run)
        return data

    update_json(HISTORY_PATH, _WHAT, mutate)
    return run_id


def finish_run(client_name: str, run_id: str, state: str, results: list, excel_name: str = "") -> None:
    """Cierra la ejecución con sus resultados (`results`: los RowResult del plan ya asignado) y suma
    lo asignado a los totales del mes de la ejecución."""
    # Un par equipo×regla cuenta una vez aunque el CSV lo repita (p. ej. dos CVE de la misma regla).
    assigned: dict[tuple, object] = {}
    failed: set[tuple] = set()
    vulnerabilities: set[str] = set()
    for result in results:
        pair = (result.computer_id, result.rule_id)
        if result.status == va.ASSIGNED:
            assigned.setdefault(pair, result.row)
            if result.row.vulnerability.strip():
                vulnerabilities.add(result.row.vulnerability.strip())
        elif result.status == va.ERROR:
            failed.add(pair)
    counts = va.count_by_status(results)
    finished_at = datetime.now().isoformat(timespec="seconds")

    def mutate(data):
        data = _validated(data)
        client = _client(data, client_name)
        run = next((r for r in client["runs"] if r["id"] == run_id), None)
        if run is None:
            raise SharedFileUnavailable(f"No se encontró la ejecución {run_id} en {_WHAT}.")
        if run.get("estado") != RUNNING:
            return None  # ya cerrada (no se suma dos veces)
        run.update({
            "estado": state,
            "fin": finished_at,
            "asignadas": len(assigned),
            "ya_asignadas": counts.get(va.ALREADY_ASSIGNED, 0),
            "errores": len(failed),
            "no_procesadas": counts.get(va.NOT_PROCESSED, 0),
            "excel": excel_name,
        })
        month = client["months"].setdefault(run["fecha"][:7], {
            "ejecuciones": 0, "reglas_asignadas": 0, "fallos": 0,
            "equipos": [], "reglas": [], "vulnerabilidades": [], "por_filial": {},
        })
        month["ejecuciones"] += 1
        month["reglas_asignadas"] += len(assigned)
        month["fallos"] += len(failed)
        month["equipos"] = sorted(set(month["equipos"]) | {row.hostname.casefold() for row in assigned.values()})
        month["reglas"] = sorted(set(month["reglas"]) | {row.rule_identifier for row in assigned.values()})
        month["vulnerabilidades"] = sorted(set(month["vulnerabilidades"]) | vulnerabilities)
        for row in assigned.values():
            filial = row.filial.strip() or "Sin filial"
            month["por_filial"][filial] = month["por_filial"].get(filial, 0) + 1
        return data

    update_json(HISTORY_PATH, _WHAT, mutate)


def purge_old(today: date | None = None) -> int:
    """Borra de SharePoint los CSV de ejecuciones con más de RETENTION_DAYS días y marca esas
    ejecuciones. Devuelve cuántos borró."""
    data = read_json(HISTORY_PATH, _WHAT)
    if data is None:
        return 0
    cutoff = (today or date.today()) - timedelta(days=RETENTION_DAYS)
    expired = [
        run for client in _validated(data)["clients"].values() for run in client["runs"]
        if not run.get("csv_eliminado") and run.get("csv") and date.fromisoformat(run["fecha"][:10]) < cutoff
    ]
    if not expired:
        return 0
    sp = sharepoint.client()
    folders = set()
    for run in expired:
        sp.delete(run["csv"])
        folders.add(run["csv"].rsplit("/", 1)[0])
    for folder in folders:  # la carpeta del mes, si quedó vacía
        if not sp.children(folder):
            sp.delete(folder)
    expired_ids = {run["id"] for run in expired}

    def mutate(current):
        current = _validated(current)
        for client in current["clients"].values():
            for run in client["runs"]:
                if run["id"] in expired_ids:
                    run["csv_eliminado"] = True
        return current

    update_json(HISTORY_PATH, _WHAT, mutate)
    return len(expired)


def client_history(client_name: str) -> dict:
    """{"months": {...}, "runs": [...]} de `client_name`, para mostrar en la app (vacío si no hay)."""
    data = _validated(read_json(HISTORY_PATH, _WHAT))
    client = data["clients"].get(client_key(client_name), {})
    return {"months": client.get("months", {}), "runs": client.get("runs", [])}


def csv_url(run: dict) -> str | None:
    """Enlace web (SharePoint) de la copia del CSV de una ejecución, si aún existe."""
    if run.get("csv_eliminado"):
        return None
    return run.get("csv_url") or None
