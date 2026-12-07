"""Modelo de "Datos de Trend Micro": equipos, reglas IPS y grupos/filiales de un cliente tal como los
devuelve la API (del caché del día, src/services/trend_cache.py), para listarlos, filtrarlos,
buscarlos, ver el detalle de cada uno y exportarlos a Excel con los campos que elija el usuario.

Sin UI (la pantalla es src/ui/trend_explorer_view.py), así se puede probar aparte.

- `flatten` aplana cada objeto de la API en {"ruta.del.campo": valor legible}: los dicts anidados
  se unen con ".", las listas de valores simples con ", " y las fechas en milisegundos (p. ej.
  lastAgentCommunication) se muestran como fecha.
- Además de los campos de la API, cada tipo tiene campos calculados con las relaciones (nombre del
  grupo y filial de un equipo, cuántos equipos tienen una regla, etc.), con el prefijo "★ ".
- La búsqueda libre mira **todos** los campos, no solo las columnas visibles.
"""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from src.services.trend_cache import COMPUTERS, GROUPS, RULES

TITLES = {COMPUTERS: "Equipos", RULES: "Reglas IPS", GROUPS: "Grupos / filiales"}
CALC = "★ "  # prefijo de los campos calculados
_MS_DATE_MIN = 10**12  # un entero mayor es una fecha en milisegundos (año 2001 en adelante)
_DATE_HINTS = ("last", "date", "time", "issue", "updated", "created")


def _fmt_date_ms(value: int) -> str:
    try:
        return datetime.fromtimestamp(value / 1000).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return str(value)


def _fmt(key: str, value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, int) and value > _MS_DATE_MIN and any(h in key.lower() for h in _DATE_HINTS):
        return _fmt_date_ms(value)
    return str(value)


def flatten(obj: dict, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in obj.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, path + "."))
        elif isinstance(value, list):
            if all(not isinstance(v, (dict, list)) for v in value):
                out[path] = ", ".join(_fmt(key, v) for v in value)
            else:
                out[path] = json.dumps(value, ensure_ascii=False)
        else:
            out[path] = _fmt(key, value)
    return out


@dataclass
class Column:
    label: str
    field: str  # ruta del campo (o campo calculado)
    width: int = 120


@dataclass
class Filter:
    label: str
    field: str


@dataclass
class Relation:
    title: str
    items: list[str]


ALL = "Todos"

COLUMNS = {
    COMPUTERS: [
        Column("Hostname", "hostName", 220),
        Column("Nombre visible", "displayName", 170),
        Column("Filial", CALC + "Filial", 150),
        Column("Grupo", CALC + "Grupo", 170),
        Column("IP", "lastIPUsed", 110),
        Column("Plataforma", "platform", 230),
        Column("Agente", "computerStatus.agentStatus", 80),
        Column("Versión", "agentVersion", 100),
        Column("IPS", "intrusionPrevention.state", 75),
        Column("Reglas", CALC + "N° reglas asignadas", 60),
        Column("Últ. comunicación", "lastAgentCommunication", 130),
    ],
    RULES: [
        Column("ID", "ID", 60),
        Column("Identifier", "identifier", 80),
        Column("Nombre", "name", 360),
        Column("Severidad", "severity", 80),
        Column("Tipo", "type", 90),
        Column("CVE", "CVE", 170),
        Column("CVSS", "CVSSScore", 55),
        Column("Equipos", CALC + "N° equipos con la regla", 70),
    ],
    GROUPS: [
        Column("ID", "ID", 60),
        Column("Nombre", "name", 220),
        Column("Ruta", CALC + "Ruta", 420),
        Column("Tipo", "type", 80),
        Column("Equipos", CALC + "N° equipos", 70),
    ],
}

FILTERS = {
    COMPUTERS: [
        Filter("Filial", CALC + "Filial"),
        Filter("Agente", "computerStatus.agentStatus"),
        Filter("IPS", "intrusionPrevention.state"),
        Filter("Plataforma", "platform"),
    ],
    RULES: [
        Filter("Severidad", "severity"),
        Filter("Tipo", "type"),
        Filter("Con CVE", CALC + "Con CVE"),
        Filter("Asignada", CALC + "Asignada a algún equipo"),
    ],
    GROUPS: [
        Filter("Filial", CALC + "Filial"),
        Filter("Con equipos", CALC + "Con equipos"),
    ],
}


class Dataset:
    """Los tres conjuntos de un cliente ya cruzados entre sí."""

    def __init__(self, client_name: str, computers: list, rules: dict, groups: list, taken_at: dict):
        self.client_name = client_name
        self.taken_at = taken_at  # {kind: datetime}
        self.objects = {COMPUTERS: computers, RULES: list(rules.values()), GROUPS: groups}

        self.group_by_id = {g.get("ID"): g for g in groups}
        self.rule_by_id = {r.get("ID"): r for r in rules.values()}
        self.computers_by_rule: dict[int, list[dict]] = defaultdict(list)
        self.computers_by_group: dict[int, list[dict]] = defaultdict(list)
        for computer in computers:
            self.computers_by_group[computer.get("groupID")].append(computer)
            for rule_id in (computer.get("intrusionPrevention") or {}).get("ruleIDs") or []:
                self.computers_by_rule[rule_id].append(computer)
        self._rows: dict[str, list[dict[str, str]]] = {}

    # ------------------------------------------------------------ relaciones

    def group_chain(self, group_id) -> list[dict]:
        """El grupo y sus ancestros, de la raíz hacia abajo."""
        chain, seen = [], set()
        while group_id in self.group_by_id and group_id not in seen:
            seen.add(group_id)
            group = self.group_by_id[group_id]
            chain.append(group)
            group_id = group.get("parentGroupID")
        return list(reversed(chain))

    def group_path(self, group_id) -> str:
        return " › ".join(g.get("name", "") for g in self.group_chain(group_id)) or "Computers (sin grupo)"

    def filial(self, group_id) -> str:
        chain = self.group_chain(group_id)
        return chain[0].get("name", "") if chain else "Computers (sin grupo)"

    @staticmethod
    def _hostname(computer: dict) -> str:
        return computer.get("hostName") or computer.get("displayName") or f"ID {computer.get('ID')}"

    def _calculated(self, kind: str, obj: dict) -> dict[str, str]:
        if kind == COMPUTERS:
            group_id = obj.get("groupID")
            rule_ids = (obj.get("intrusionPrevention") or {}).get("ruleIDs") or []
            return {
                CALC + "Filial": self.filial(group_id),
                CALC + "Grupo": (self.group_by_id.get(group_id) or {}).get("name", "Computers (sin grupo)"),
                CALC + "Ruta del grupo": self.group_path(group_id),
                CALC + "N° reglas asignadas": str(len(rule_ids)),
            }
        if kind == RULES:
            count = len(self.computers_by_rule.get(obj.get("ID"), []))
            return {
                CALC + "N° equipos con la regla": str(count),
                CALC + "Asignada a algún equipo": "Sí" if count else "No",
                CALC + "Con CVE": "Sí" if obj.get("CVE") else "No",
            }
        count = len(self.computers_by_group.get(obj.get("ID"), []))
        return {
            CALC + "Ruta": self.group_path(obj.get("ID")),
            CALC + "Filial": self.filial(obj.get("ID")),
            CALC + "N° equipos": str(count),
            CALC + "Con equipos": "Sí" if count else "No",
        }

    def relations(self, kind: str, obj: dict) -> list[Relation]:
        if kind == COMPUTERS:
            rule_ids = (obj.get("intrusionPrevention") or {}).get("ruleIDs") or []
            rules = []
            for rule_id in rule_ids:
                rule = self.rule_by_id.get(rule_id)
                rules.append(f"{rule.get('identifier', '')} · {rule.get('name', '')}" if rule else f"ID {rule_id} (no está en el catálogo)")
            return [
                Relation("Grupo", [self.group_path(obj.get("groupID"))]),
                Relation(f"Reglas IPS asignadas ({len(rules)})", sorted(rules)),
            ]
        if kind == RULES:
            hosts = sorted(self._hostname(c) for c in self.computers_by_rule.get(obj.get("ID"), []))
            return [Relation(f"Equipos con la regla asignada ({len(hosts)})", hosts)]
        children = sorted(g.get("name", "") for g in self.objects[GROUPS] if g.get("parentGroupID") == obj.get("ID"))
        hosts = sorted(self._hostname(c) for c in self.computers_by_group.get(obj.get("ID"), []))
        return [
            Relation("Ruta", [self.group_path(obj.get("ID"))]),
            Relation(f"Subgrupos ({len(children)})", children),
            Relation(f"Equipos en el grupo ({len(hosts)})", hosts),
        ]

    # ------------------------------------------------------------ filas, filtros, búsqueda

    def rows(self, kind: str) -> list[dict[str, str]]:
        """Cada objeto aplanado + sus campos calculados (se calcula una vez por tipo)."""
        if kind not in self._rows:
            self._rows[kind] = [
                {**self._calculated(kind, obj), **flatten(obj)} for obj in self.objects[kind]
            ]
        return self._rows[kind]

    def filter_options(self, kind: str, field: str) -> list[tuple[str, int]]:
        counts = Counter(row.get(field, "") or "(vacío)" for row in self.rows(kind))
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))

    def query(self, kind: str, text: str = "", filters: dict[str, str] | None = None) -> list[int]:
        """Índices de las filas que cumplen los filtros y contienen `text` en algún campo."""
        needle = " ".join((text or "").split()).casefold()
        active = {f: v for f, v in (filters or {}).items() if v and v != ALL}
        result = []
        for idx, row in enumerate(self.rows(kind)):
            if any((row.get(field, "") or "(vacío)") != value for field, value in active.items()):
                continue
            if needle and not any(needle in value.casefold() for value in row.values() if value):
                continue
            result.append(idx)
        return result

    def object(self, kind: str, idx: int) -> dict:
        return self.objects[kind][idx]

    def all_fields(self, kind: str) -> list[str]:
        """Todos los campos del tipo para exportar: primero los calculados y las columnas
        visibles, después el resto en orden alfabético."""
        seen: dict[str, None] = {}
        for column in COLUMNS[kind]:
            seen[column.field] = None
        for row in self.rows(kind):
            for field in row:
                if field.startswith(CALC):
                    seen.setdefault(field, None)
        others = sorted({field for row in self.rows(kind) for field in row} - set(seen))
        return list(seen) + others

    def export(self, kind: str, indices: list[int], fields: list[str], path: Path,
               on_progress: Callable[[int], None] | None = None) -> Path:
        rows = self.rows(kind)
        wb = Workbook(write_only=False)
        ws = wb.active
        ws.title = TITLES[kind][:31]
        ws.append(fields)
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F4E78")
        for n, idx in enumerate(indices, start=1):
            ws.append([rows[idx].get(field, "") for field in fields])
            if on_progress and n % 500 == 0:
                on_progress(n)
        for col, field in enumerate(fields, start=1):
            ws.column_dimensions[get_column_letter(col)].width = min(max(12, len(field) + 2), 60)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        wb.save(path)
        return path
