"""Escaneo secuencial de recomendaciones IPS (asignar/desasignar) por equipo.

A diferencia del reporte de firmas asignadas (un solo GET a /computers), aquí hay que
consultar un endpoint por cada equipo, lo que puede tardar bastante con miles de equipos.
Este módulo persiste el progreso en disco cada `log_every` equipos y también si el escaneo
se interrumpe por una excepción, para poder reanudarlo después desde la misma posición.
"""

import json

import requests

from src.services.trendmicro_api import TrendMicroApiError


class ScanCancelled(Exception):
    """El usuario canceló el escaneo antes de que terminara."""


def _resolve_identifiers(rule_ids, rules_cache: dict) -> list:
    identifiers = []
    for rule_id in rule_ids:
        identifier = rules_cache.get(str(rule_id), {}).get("identifier", "")
        if identifier:
            identifiers.append(identifier)
    return list(dict.fromkeys(identifiers))


def _computer_row(computer: dict, assignment: dict, rules_cache: dict) -> dict:
    status = computer.get("computerStatus", {}) or {}
    recommended_ids = assignment.get("recommendedToAssignRuleIDs", []) or []
    unassigned_ids = assignment.get("recommendedToUnassignRuleIDs", []) or []
    return {
        "ID": computer.get("ID", ""),
        "Host Name": computer.get("hostName", ""),
        "Last IP Used": computer.get("lastIPUsed", ""),
        "Platform": computer.get("platform", ""),
        "groupID": computer.get("groupID", ""),
        "Agent Version": computer.get("agentVersion", ""),
        "Agent Status": status.get("agentStatus", ""),
        "Agent Status Messages": ", ".join(status.get("agentStatusMessages", [])),
        "Recommended_RuleIDs": recommended_ids,
        "Recommended_RuleIdent": _resolve_identifiers(recommended_ids, rules_cache),
        "Unassigned_RuleIDs": unassigned_ids,
        "Unassigned_RuleIdent": _resolve_identifiers(unassigned_ids, rules_cache),
    }


def _save_cache(cache_path, rows, missing_ids, last_position, total_computers, completed) -> None:
    payload = {
        "last_position": last_position,
        "total_computers": total_computers,
        "completed": completed,
        "rows": rows,
        "missing_ids": missing_ids,
    }
    cache_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def scan_recommendations(
    api,
    computers: list,
    rules_cache: dict,
    cache_path,
    start_index: int = 0,
    existing_rows: list | None = None,
    existing_missing_ids: list | None = None,
    log_every: int = 50,
    on_progress=None,
    should_cancel=None,
) -> dict:
    """Escanea equipos secuencialmente pidiendo sus recomendaciones IPS (asignar/desasignar),
    resolviendo los rule IDs contra `rules_cache`. Persiste `cache_path` cada `log_every`
    equipos y una vez más al finalizar (éxito, excepción o cancelación), para poder reanudar
    si se corta.

    `should_cancel`, si se pasa, se consulta antes de cada equipo; si devuelve True se
    levanta `ScanCancelled` (el progreso hasta ese punto queda persistido igual).

    Devuelve {"rows", "missing_ids", "last_position", "total_computers", "completed"}.
    """
    rows = list(existing_rows) if existing_rows else []
    missing_ids = list(existing_missing_ids) if existing_missing_ids else []
    total = len(computers)
    start_index = max(0, min(start_index, total))
    position = start_index
    completed = False

    try:
        for position in range(start_index, total):
            if should_cancel and should_cancel():
                raise ScanCancelled()
            computer = computers[position]
            computer_id = computer.get("ID")
            try:
                assignment = api.fetch_ips_assignments(computer_id)
            except (TrendMicroApiError, requests.RequestException) as ex:
                missing_ids.append({"position": position, "id": computer_id, "error": str(ex)})
            else:
                rows.append(_computer_row(computer, assignment, rules_cache))

            if (position + 1) % log_every == 0:
                _save_cache(cache_path, rows, missing_ids, position + 1, total, False)
                if on_progress:
                    on_progress(position + 1, total, len(missing_ids))

        completed = True
        return {
            "rows": rows,
            "missing_ids": missing_ids,
            "last_position": total,
            "total_computers": total,
            "completed": True,
        }
    finally:
        final_position = total if completed else position
        _save_cache(cache_path, rows, missing_ids, final_position, total, completed)
