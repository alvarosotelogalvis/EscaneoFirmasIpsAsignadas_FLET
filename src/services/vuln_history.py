"""Histórico de Vuln. Management, en SharePoint (vía Microsoft Graph) y separado por cliente.

Vive junto al histórico de KPIs del informe mensual, en su propio directorio de la biblioteca:

    <settings.HISTORY_DIR>/vuln_management/
        historial_vuln_management.json
        csv/<cliente>/<AAAA-MM>/<AAAAMMDD_HHMMSS>_<usuario>_<nombre original>.csv
        resultados/<cliente>/<AAAA-MM>/<AAAAMMDD_HHMMSS>_<usuario>_<Excel de resultado>.xlsx

Se registran "Asignar" y "Verificar", cada uno con su Excel de resultado (estado de cada fila):
- `start_run`, al confirmar la asignación y antes de enviar nada: sube una copia exacta del CSV
  cargado y agrega la ejecución "En curso" (fecha, usuario, cliente, archivo). Si no se puede
  guardar, la asignación no empieza: cada asignación debe quedar registrada.
- `finish_run`, al terminar (completa, cancelada o detenida): sube el Excel de resultado, guarda
  los conteos de la ejecución y suma a los totales del mes del cliente (reglas asignadas, equipos
  impactados, reglas distintas, vulnerabilidades cubiertas, por filial, fallos). "Ya asignada" no
  suma: no es una asignación nueva.
- `record_verification`: sube el Excel de la verificación y la registra con sus conteos. No suma
  a los totales del mes (no cambia nada en la consola).

Retención (`purge_old`): las ejecuciones con más de `RETENTION_DAYS` días se borran del histórico
junto con sus archivos en SharePoint; los totales del mes se conservan. Las que siguen "En curso"
tras `STALE_RUNNING_HOURS` (la app se cerró a mitad) se marcan "Interrumpida".

Formato del JSON:

    {"version": 1, "clients": {"bancolombia": {"name": "Bancolombia",
        "months": {"2026-10": {"ejecuciones": 2, "reglas_asignadas": 120, "fallos": 1,
                               "equipos": [...], "reglas": [...], "vulnerabilidades": [...],
                               "por_filial": {"BAM": 80, ...}}},
        "runs": [{"id": ..., "tipo": "Asignación" | "Verificación", "fecha": ..., "usuario": ...,
                  "csv_original": ..., "csv": <ruta en la biblioteca>, "csv_url": <enlace web>,
                  "filas": ..., "estado": ..., "asignadas": ..., "ya_asignadas": ..., "no_asignadas": ...,
                  "errores": ..., "no_procesadas": ..., "no_encontradas": ...,
                  "excel": <nombre>, "excel_ruta": <ruta en la biblioteca>, "excel_url": <enlace web>}]}}}

En "Asignación", `asignadas` y `errores` cuentan pares equipo×regla distintos; en "Verificación",
filas del CSV (como su Excel). Las verificaciones no llevan copia del CSV: su Excel ya trae cada fila.
"""

import re
from datetime import datetime, timedelta
from pathlib import Path

from src.services import sharepoint
from src.services import vuln_assigner as va
from src.services.monthly.settings import HISTORY_DIR
from src.services.shared_store import SharedFileUnavailable, client_key, read_json, update_json

RETENTION_DAYS = 180
STALE_RUNNING_HOURS = 24
MAX_NAME_CHARS = 50  # del nombre original en las copias
VERSION = 1
BASE_DIR = f"{HISTORY_DIR}/vuln_management"
HISTORY_PATH = f"{BASE_DIR}/historial_vuln_management.json"
CSV_DIR = f"{BASE_DIR}/csv"
RESULTS_DIR = f"{BASE_DIR}/resultados"
_WHAT = "el histórico de Vuln. Management"

# Tipos de ejecución.
ASSIGNMENT = "Asignación"
VERIFICATION = "Verificación"

# Estados de una ejecución.
RUNNING = "En curso"
FINISHED = "Terminada"
CANCELLED = "Cancelada"
STOPPED = "Detenida"
INTERRUPTED = "Interrumpida"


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


def _new_run_id(now: datetime, user_email: str) -> str:
    return f"{now:%Y%m%d_%H%M%S}_{_safe(user_email.split('@')[0])[:30]}"


def _upload_copy(base_dir: str, client_name: str, run_id: str, path: Path) -> tuple[str, str]:
    """Sube una copia de `path` a la carpeta del cliente y del mes de la ejecución. Devuelve
    (ruta en la biblioteca, enlace web)."""
    remote = (
        f"{base_dir}/{_safe(client_key(client_name))[:40]}/{run_id[:4]}-{run_id[4:6]}/"
        f"{run_id}_{_safe(path.stem)[:MAX_NAME_CHARS]}{path.suffix}"
    )
    try:
        content = path.read_bytes()
    except OSError as ex:
        raise SharedFileUnavailable(f"No se pudo leer {path.name} para guardarlo en el histórico: {ex}") from ex
    uploaded = sharepoint.client().upload(remote, content, create_only=True)
    return remote, uploaded.get("webUrl", "")


def _counts(results: list) -> dict:
    counts = va.count_by_status(results)
    return {
        "ya_asignadas": counts.get(va.ALREADY_ASSIGNED, 0),
        "no_asignadas": counts.get(va.NOT_ASSIGNED, 0),
        "no_procesadas": counts.get(va.NOT_PROCESSED, 0),
        "no_encontradas": sum(
            counts.get(s, 0) for s in (va.COMPUTER_NOT_FOUND, va.DUPLICATE_HOSTNAME, va.RULE_NOT_FOUND)
        ),
    }


def start_run(client_name: str, user_email: str, csv_path: str | Path, rows: int) -> str:
    """Sube la copia del CSV y registra la ejecución "En curso". Devuelve su id."""
    now = datetime.now()
    run_id = _new_run_id(now, user_email)
    original = Path(csv_path)
    remote, url = _upload_copy(CSV_DIR, client_name, run_id, original)
    run = {
        "id": run_id,
        "tipo": ASSIGNMENT,
        "fecha": now.isoformat(timespec="seconds"),
        "usuario": user_email,
        "cliente": client_name,
        "csv_original": original.name,
        "csv": remote,
        "csv_url": url,
        "filas": rows,
        "estado": RUNNING,
    }

    def mutate(data):
        data = _validated(data)
        _client(data, client_name)["runs"].append(run)
        return data

    update_json(HISTORY_PATH, _WHAT, mutate)
    return run_id


def finish_run(client_name: str, run_id: str, state: str, results: list, excel_path: str | Path | None = None) -> None:
    """Cierra la ejecución con sus resultados (`results`: los RowResult del plan ya asignado), sube
    su Excel de resultado y suma lo asignado a los totales del mes de la ejecución. Si el Excel no se
    pudo subir, los conteos igual quedan guardados y luego se levanta el error."""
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
    finished_at = datetime.now().isoformat(timespec="seconds")

    excel: dict = {}
    upload_error = None
    if excel_path:
        excel_path = Path(excel_path)
        excel["excel"] = excel_path.name
        try:
            excel["excel_ruta"], excel["excel_url"] = _upload_copy(RESULTS_DIR, client_name, run_id, excel_path)
        except (ValueError, OSError) as ex:
            upload_error = ex

    def mutate(data):
        data = _validated(data)
        client = _client(data, client_name)
        run = next((r for r in client["runs"] if r["id"] == run_id), None)
        if run is None:
            raise SharedFileUnavailable(f"No se encontró la ejecución {run_id} en {_WHAT}.")
        if run.get("estado") not in (RUNNING, INTERRUPTED):
            return None  # ya cerrada (no se suma dos veces)
        run.update({
            "estado": state,
            "fin": finished_at,
            "asignadas": len(assigned),
            "errores": len(failed),
            **_counts(results),
            **excel,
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
    if upload_error:
        raise SharedFileUnavailable(
            f"Los conteos quedaron en el histórico, pero no se pudo subir el Excel de resultado: {upload_error}"
        ) from upload_error


def record_verification(client_name: str, user_email: str, csv_name: str, results: list, excel_path: str | Path) -> None:
    """Registra una verificación ya terminada (`results`: los RowResult tras `mark_for_verification`)
    y sube su Excel de resultado."""
    now = datetime.now()
    run_id = _new_run_id(now, user_email)
    excel_path = Path(excel_path)
    remote, url = _upload_copy(RESULTS_DIR, client_name, run_id, excel_path)
    run = {
        "id": run_id,
        "tipo": VERIFICATION,
        "fecha": now.isoformat(timespec="seconds"),
        "usuario": user_email,
        "cliente": client_name,
        "csv_original": csv_name,
        "filas": len(results),
        "estado": FINISHED,
        "asignadas": va.count_by_status(results).get(va.ASSIGNED, 0),
        "errores": 0,
        **_counts(results),
        "excel": excel_path.name,
        "excel_ruta": remote,
        "excel_url": url,
    }

    def mutate(data):
        data = _validated(data)
        _client(data, client_name)["runs"].append(run)
        return data

    update_json(HISTORY_PATH, _WHAT, mutate)


def purge_old(now: datetime | None = None) -> tuple[int, int]:
    """Borra las ejecuciones con más de RETENTION_DAYS días (y sus CSV y Excel en SharePoint) y marca
    "Interrumpida" las que siguen "En curso" tras STALE_RUNNING_HOURS. Devuelve (borradas, interrumpidas)."""
    now = now or datetime.now()
    data = read_json(HISTORY_PATH, _WHAT)
    if data is None:
        return 0, 0
    cutoff = now - timedelta(days=RETENTION_DAYS)
    stale = now - timedelta(hours=STALE_RUNNING_HOURS)
    expired, interrupted = [], set()
    for key, client in _validated(data)["clients"].items():
        for run in client["runs"]:
            started = datetime.fromisoformat(run["fecha"])
            if started < cutoff:
                expired.append((key, run))
            elif run.get("estado") == RUNNING and started < stale:
                interrupted.add((key, run["id"]))
    if not expired and not interrupted:
        return 0, 0

    sp = sharepoint.client()
    folders = set()
    for _, run in expired:
        for path in (run.get("csv"), run.get("excel_ruta")):
            if path:
                sp.delete(path)
                folders.add(path.rsplit("/", 1)[0])
    for folder in folders:  # la carpeta del mes, si quedó vacía
        if not sp.children(folder):
            sp.delete(folder)
    expired_ids = {(key, run["id"]) for key, run in expired}

    def mutate(current):
        current = _validated(current)
        for key, client in current["clients"].items():
            client["runs"] = [run for run in client["runs"] if (key, run["id"]) not in expired_ids]
            for run in client["runs"]:
                if (key, run["id"]) in interrupted and run.get("estado") == RUNNING:
                    run["estado"] = INTERRUPTED
        return current

    update_json(HISTORY_PATH, _WHAT, mutate)
    return len(expired), len(interrupted)


def client_history(client_name: str) -> dict:
    """{"months": {...}, "runs": [...]} de `client_name`, para mostrar en la app (vacío si no hay)."""
    data = _validated(read_json(HISTORY_PATH, _WHAT))
    client = data["clients"].get(client_key(client_name), {})
    return {"months": client.get("months", {}), "runs": client.get("runs", [])}
