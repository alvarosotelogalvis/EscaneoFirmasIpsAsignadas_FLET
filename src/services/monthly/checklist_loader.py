"""Carga del checklist "Checklist CWS Global.xlsx", la fuente de datos principal del informe mensual.

Se lee siempre de SharePoint (`settings.CHECKLIST_PATH`, vía Microsoft Graph), nunca de una copia
local: la información debe estar centralizada. Se abre con openpyxl en modo read_only (sin pandas):
dbComputer y dbIntrusion pasan de ~70k-85k filas y tardan ~20-30s en leerse, así que el resultado se
guarda en cache/informe_mensual/checklist.pkl junto con la versión del archivo en SharePoint (eTag).
Mientras el Excel no cambie en SharePoint, las siguientes cargas salen del pickle en un par de
segundos, sin descargarlo (pesa ~28 MB).

- Hojas de datos (DATA_SHEETS): primera fila = encabezados, y una columna de fecha que se usa para
  filtrar por el periodo del informe (`Table.filter_dates`).
- Hojas "crudas" (RAW_SHEETS): tablas pequeñas de referencia con formato libre (encabezados en la
  fila 2, celdas sueltas, etc.); se guardan tal cual y cada vista toma el rango que necesita.

Una hoja que falte no invalida la carga: se reporta en `missing_sheets` y solo fallan las vistas
que dependen de ella.
"""

import pickle
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import openpyxl

from src.services import sharepoint
from src.services.monthly.settings import CHECKLIST_PATH
from src.utils.paths import checklist_cache_file

# Hoja -> columna de fecha usada para filtrar por periodo.
DATA_SHEETS = {
    "dbComputer": "Fecha Log",
    "dbIntrusion": "Fecha log",
}
RAW_SHEETS = (
    "Politicas sin dueño y SO",
    "1. Informe mensual",
)

# Súbelo si cambia la estructura de ChecklistData, para invalidar pickles viejos.
_CACHE_VERSION = 2

_DATE_FORMATS = ("%d/%m/%Y", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S")


class ChecklistError(Exception):
    pass


@dataclass
class Table:
    headers: list
    rows: list

    def index(self, column: str) -> int:
        try:
            return self.headers.index(column)
        except ValueError:
            raise ChecklistError(f"La columna '{column}' no existe en la hoja.") from None

    def column(self, name: str) -> list:
        i = self.index(name)
        return [row[i] for row in self.rows]

    def filter_dates(self, column: str, start: date, end: date) -> "Table":
        """Filas cuya fecha en `column` cae en [start, end], ambos días incluidos."""
        i = self.index(column)
        rows = [row for row in self.rows if start <= row[i].date() <= end]
        return Table(headers=self.headers, rows=rows)

    def latest_snapshot(self, column: str) -> "Table":
        """Solo las filas del día más reciente en `column`. dbComputer trae una foto completa del
        inventario por fecha de carga (normalmente una al mes); sumar varias fotos contaría los
        mismos equipos más de una vez."""
        if not self.rows:
            return self
        i = self.index(column)
        latest = max(row[i] for row in self.rows).date()
        return Table(headers=self.headers, rows=[row for row in self.rows if row[i].date() == latest])


@dataclass
class ChecklistData:
    source_path: str
    loaded_at: str
    tables: dict = field(default_factory=dict)
    raw_sheets: dict = field(default_factory=dict)
    missing_sheets: list = field(default_factory=list)

    def table(self, name: str) -> Table:
        if name not in self.tables:
            raise ChecklistError(f"El checklist no tiene la hoja '{name}'.")
        return self.tables[name]

    def raw(self, name: str) -> list:
        if name not in self.raw_sheets:
            raise ChecklistError(f"El checklist no tiene la hoja '{name}'.")
        return self.raw_sheets[name]

    def date_range(self, name: str) -> tuple[date, date] | None:
        table = self.tables.get(name)
        if not table or not table.rows:
            return None
        dates = table.column(DATA_SHEETS[name])
        return min(dates).date(), max(dates).date()


def _parse_date(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str):
        text = value.strip()
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
    return None


def _read_data_sheet(ws, date_column: str) -> Table:
    rows_iter = ws.iter_rows(values_only=True)
    raw_headers = next(rows_iter, ())
    headers = [h.strip() if isinstance(h, str) else h for h in raw_headers]
    # Recorta columnas vacías al final (Excel suele reportar columnas "usadas" sin encabezado).
    while headers and headers[-1] in (None, ""):
        headers.pop()
    width = len(headers)
    if date_column not in headers:
        raise ChecklistError(f"La hoja '{ws.title}' no tiene la columna '{date_column}'.")
    date_idx = headers.index(date_column)

    rows = []
    for raw in rows_iter:
        row = list(raw[:width])
        if len(row) < width:
            row.extend([None] * (width - len(row)))
        # Igual que el portal original: filas sin fecha válida se descartan.
        parsed = _parse_date(row[date_idx])
        if parsed is None:
            continue
        row[date_idx] = parsed
        rows.append(tuple(row))
    return Table(headers=headers, rows=rows)


def _read_raw_sheet(ws) -> list:
    return [tuple(row) for row in ws.iter_rows(values_only=True)]


def load_checklist(progress_cb=None, use_cache: bool = True) -> ChecklistData:
    """Carga el checklist de SharePoint: desde el caché si el Excel no cambió allí, o descargándolo
    y leyéndolo si cambió (y actualiza el caché). `progress_cb(mensaje)` recibe avisos de avance
    legibles para la UI."""

    def report(message: str):
        if progress_cb:
            progress_cb(message)

    report("Consultando el checklist en SharePoint...")
    try:
        meta = sharepoint.client().item(CHECKLIST_PATH)
    except sharepoint.SharePointUnavailable as ex:
        raise ChecklistError(str(ex)) from ex
    if meta is None:
        raise ChecklistError(f"No existe el checklist en {sharepoint.label(CHECKLIST_PATH)}.")
    fingerprint = (_CACHE_VERSION, CHECKLIST_PATH, meta.get("eTag"), meta.get("size"))
    cache_path = checklist_cache_file()
    if use_cache and cache_path.exists():
        try:
            with cache_path.open("rb") as f:
                cached = pickle.load(f)
            if cached.get("fingerprint") == fingerprint:
                report("Checklist cargado desde caché (el Excel no ha cambiado en SharePoint).")
                return cached["data"]
        except Exception:  # noqa: BLE001 - caché corrupto o de otra versión: se regenera
            pass

    size_mb = (meta.get("size") or 0) / 1_000_000
    report(f"Descargando el checklist desde SharePoint ({size_mb:.0f} MB)...")
    path = cache_path.with_name("checklist_descarga.xlsx")
    try:
        sharepoint.client().download_to(CHECKLIST_PATH, path)
    except sharepoint.SharePointUnavailable as ex:
        raise ChecklistError(str(ex)) from ex

    report("Abriendo el Excel del checklist (puede tardar hasta un minuto)...")
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as ex:  # noqa: BLE001
        path.unlink(missing_ok=True)
        raise ChecklistError(f"No se pudo abrir el Excel descargado de SharePoint: {ex}") from ex

    data = ChecklistData(
        source_path=sharepoint.label(CHECKLIST_PATH), loaded_at=datetime.now().isoformat(timespec="seconds")
    )
    try:
        for sheet, date_column in DATA_SHEETS.items():
            if sheet not in wb.sheetnames:
                data.missing_sheets.append(sheet)
                continue
            report(f"Leyendo hoja '{sheet}'...")
            data.tables[sheet] = _read_data_sheet(wb[sheet], date_column)
            report(f"Hoja '{sheet}': {len(data.tables[sheet].rows)} filas.")
        for sheet in RAW_SHEETS:
            if sheet not in wb.sheetnames:
                data.missing_sheets.append(sheet)
                continue
            data.raw_sheets[sheet] = _read_raw_sheet(wb[sheet])
    finally:
        wb.close()
        path.unlink(missing_ok=True)  # la copia descargada solo sirve para leerla

    with cache_path.open("wb") as f:
        pickle.dump({"fingerprint": fingerprint, "data": data}, f, protocol=pickle.HIGHEST_PROTOCOL)
    return data
