"""Datos revisables de una vista del informe mensual, antes de generar el HTML.

Cada vista con revisión se porta en dos pasos (ver catalog.py):
- `prepare(checklist, inicio, fin) -> ViewReview`: calcula los datos base en tablas editables.
- `render(review, inicio, fin) -> html`: arma el HTML con los datos finales (los editados, si los
  hay), recalculando lo derivado (porcentajes, totales, deltas), y guarda el histórico.

Entre los dos pasos la UI muestra el diálogo de revisión (src/ui/review_dialog.py), donde el
usuario corrige valores o quita filas. Las tablas guardan una copia de lo calculado para marcar lo
editado, poder restaurarlo y dejar constancia en el histórico.

En el histórico se guardan los datos **corregidos** (lo que se presentó en el informe, para que
las comparaciones mes a mes sean consistentes); si hubo cambios se agregan `"editado": true`, el
cálculo original en `"calculado"` y la lista de `"cambios"` (ver `history_data`).
"""

import copy
from dataclasses import dataclass, field
from typing import Callable

# Tipos de columna que entiende el diálogo.
INT = "int"
FLOAT = "float"
TEXT = "text"
CHOICE = "choice"

REMOVED = "_removed"  # marca interna de una fila quitada (se conserva para poder restaurarla)


@dataclass
class Column:
    key: str
    label: str
    kind: str = INT
    editable: bool = True
    choices: list[str] | None = None  # para CHOICE
    width: int = 110


@dataclass
class ReviewTable:
    key: str
    title: str
    columns: list[Column]
    rows: list[dict]
    removable: bool = False
    note: str = ""
    original: list[dict] = field(default_factory=list)

    def __post_init__(self):
        for i, row in enumerate(self.rows):
            row.setdefault("_id", i)
        self.original = copy.deepcopy(self.rows)

    def active_rows(self) -> list[dict]:
        """Filas no quitadas, sin las claves internas."""
        return [{k: v for k, v in row.items() if not k.startswith("_")} for row in self.rows if not row.get(REMOVED)]

    def original_rows(self) -> list[dict]:
        return [{k: v for k, v in row.items() if not k.startswith("_")} for row in self.original]

    def original_row(self, row: dict) -> dict:
        return next(o for o in self.original if o["_id"] == row["_id"])

    def is_changed(self, row: dict, column: str) -> bool:
        return row.get(column) != self.original_row(row).get(column)

    def restore(self) -> None:
        self.rows = copy.deepcopy(self.original)

    def _row_label(self, row: dict) -> str:
        first = self.columns[0].key
        return str(row.get("_label") or row.get(first, ""))

    def changes(self) -> list[str]:
        out = []
        for row in self.rows:
            label = self._row_label(self.original_row(row))
            if row.get(REMOVED):
                out.append(f"{self.title} · quitada: {label}")
                continue
            for col in self.columns:
                if col.editable and self.is_changed(row, col.key):
                    out.append(f"{self.title} · {label} · {col.label}: {self.original_row(row).get(col.key)} → {row.get(col.key)}")
        return out


@dataclass
class ViewReview:
    view_key: str
    title: str
    tables: list[ReviewTable]
    context: dict = field(default_factory=dict)  # datos no editables que necesita render()
    client: str = ""  # cliente objetivo (lo pone catalog._ported); render() lo usa para el histórico
    note: str = ""  # aclaración general para el diálogo

    def table(self, key: str) -> ReviewTable:
        return next(t for t in self.tables if t.key == key)

    def current(self) -> dict[str, list[dict]]:
        return {t.key: t.active_rows() for t in self.tables}

    def calculated(self) -> dict[str, list[dict]]:
        return {t.key: t.original_rows() for t in self.tables}

    def changes(self) -> list[str]:
        return [change for t in self.tables for change in t.changes()]

    @property
    def edited(self) -> bool:
        return bool(self.changes())

    def restore(self) -> None:
        for t in self.tables:
            t.restore()


def history_data(
    review: ViewReview, payload: Callable[[dict[str, list[dict]]], dict], tables: list[str] | None = None,
) -> dict:
    """Lo que se guarda en el histórico: `payload` aplicado a los datos corregidos y, si hubo
    cambios, también al cálculo original, para poder auditar. Con `tables`, solo cuentan los
    cambios de esas tablas (para vistas con tablas que no son del mes del periodo)."""
    data = payload(review.current())
    changes = review.changes() if tables is None else [c for t in tables for c in review.table(t).changes()]
    if changes:
        data["editado"] = True
        data["calculado"] = payload(review.calculated())
        data["cambios"] = changes
    return data
