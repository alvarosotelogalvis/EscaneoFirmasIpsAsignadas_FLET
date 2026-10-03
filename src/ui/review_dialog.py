"""Diálogo "Revisar datos de la vista" del informe mensual (modelo en
src/services/monthly/review.py).

Muestra cada tabla de la vista con sus valores editables. Permite corregir valores, quitar filas
(y volver a ponerlas), restaurar lo calculado fila por fila o todo de una vez. Lo editado se resalta
y no se puede generar mientras haya un valor inválido.
"""

import flet as ft

from src import theme
from src.services.monthly.review import CHOICE, FLOAT, INT, REMOVED, Column, ReviewTable, ViewReview

ACTIONS_WIDTH = 80


def _parse(column: Column, text: str):
    """Valor tipado o ValueError con el mensaje para el usuario."""
    text = (text or "").strip()
    if column.kind == INT:
        if not text.isdigit():
            raise ValueError("Número entero ≥ 0")
        return int(text)
    if column.kind == FLOAT:
        try:
            value = float(text.replace(",", "."))
        except ValueError:
            raise ValueError("Número") from None
        if value < 0:
            raise ValueError("Número ≥ 0")
        return value
    if not text:
        raise ValueError("No puede ir vacío")
    return text


class ReviewDialog:
    def __init__(self, page: ft.Page, review: ViewReview, on_confirm, on_cancel):
        self.page = page
        self.review = review
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel
        self._invalid: set[tuple[str, int, str]] = set()  # (tabla, fila, columna) con valor inválido

        self.changes_text = ft.Text("", size=12, selectable=True)
        self.btn_generate = ft.FilledButton("Generar vista", icon=ft.Icons.CHECK, on_click=self._confirm)
        self.body = ft.Column(spacing=14, scroll=ft.ScrollMode.AUTO, height=440)

    # ------------------------------------------------------------------ UI

    def show(self) -> None:
        self._rebuild(update=False)
        header = [
            ft.Text(
                "Estos son los datos que aparecerán en la vista. Puedes corregir valores o quitar filas; "
                "los porcentajes y totales se recalculan al generar.",
                size=12, color=theme.MUTED_LIGHT, selectable=True,
            ),
        ]
        if self.review.note:
            header.append(ft.Text(self.review.note, size=12, color=theme.MUTED_LIGHT, selectable=True))
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Revisar datos · {self.review.title}", selectable=True),
            content=ft.Container(
                width=640,
                content=ft.Column(spacing=8, tight=True, controls=[*header, ft.Divider(), self.body, self.changes_text]),
            ),
            actions=[
                ft.TextButton("Restaurar todo", icon=ft.Icons.RESTART_ALT, on_click=self._restore_all),
                ft.TextButton("Cancelar", on_click=self._cancel),
                self.btn_generate,
            ],
        )
        self.page.show_dialog(dialog)

    def _rebuild(self, update: bool = True) -> None:
        self._invalid.clear()
        self.body.controls = [self._table_control(table) for table in self.review.tables]
        self._refresh_summary(update=False)
        if update:
            self.page.update()

    def _table_control(self, table: ReviewTable) -> ft.Control:
        header = ft.Row(
            spacing=6,
            controls=[
                *[ft.Container(ft.Text(c.label, size=12, weight=ft.FontWeight.W_600, selectable=True), width=c.width)
                  for c in table.columns],
                ft.Container(width=ACTIONS_WIDTH),
            ],
        )
        controls = [ft.Text(table.title, size=14, weight=ft.FontWeight.W_700, selectable=True)]
        if table.note:
            controls.append(ft.Text(table.note, size=11, color=theme.MUTED_LIGHT, selectable=True))
        controls.append(header)
        controls += [self._row_control(table, row) for row in table.rows]
        if not table.rows:
            controls.append(ft.Text("Sin datos en el periodo.", size=12, italic=True, selectable=True))
        return ft.Column(spacing=4, controls=controls)

    def _row_control(self, table: ReviewTable, row: dict) -> ft.Control:
        removed = bool(row.get(REMOVED))
        cells = [self._cell(table, row, column, removed) for column in table.columns]

        actions = []
        if not removed and any(table.is_changed(row, c.key) for c in table.columns):
            actions.append(ft.IconButton(
                ft.Icons.UNDO, icon_size=18, tooltip="Restaurar valores calculados de esta fila",
                on_click=lambda e, t=table, r=row: self._restore_row(t, r),
            ))
        if table.removable:
            actions.append(ft.IconButton(
                ft.Icons.RESTORE_FROM_TRASH if removed else ft.Icons.DELETE_OUTLINE,
                icon_size=18,
                icon_color=None if removed else theme.ERROR,
                tooltip="Volver a incluir esta fila" if removed else "Quitar esta fila de la vista",
                on_click=lambda e, r=row: self._toggle_removed(r),
            ))
        if removed:
            cells.append(ft.Text("Quitada", size=11, italic=True, color=theme.ERROR, selectable=True))
        return ft.Row(
            spacing=6,
            opacity=0.55 if removed else 1,
            controls=[*cells, ft.Container(ft.Row(actions, spacing=0), width=ACTIONS_WIDTH)],
        )

    def _cell(self, table: ReviewTable, row: dict, column: Column, removed: bool) -> ft.Control:
        value = row.get(column.key, "")
        if not column.editable or removed:
            text = ft.Text(
                str(value), size=13, selectable=True, italic=removed,
                color=theme.MUTED_LIGHT if removed else None,
            )
            return ft.Container(text, width=column.width)

        changed_color = theme.WARNING if table.is_changed(row, column.key) else None
        if column.kind == CHOICE:
            return ft.Dropdown(
                value=str(value), width=column.width, dense=True, text_size=13, border_color=changed_color,
                options=[ft.dropdown.Option(choice) for choice in column.choices or []],
                on_select=lambda e, t=table, r=row, c=column: self._on_value(e, t, r, c),
            )
        numeric = column.kind in (INT, FLOAT)
        return ft.TextField(
            value=str(value), width=column.width, dense=True, text_size=13, border_color=changed_color,
            text_align=ft.TextAlign.RIGHT if numeric else ft.TextAlign.LEFT,
            keyboard_type=ft.KeyboardType.NUMBER if numeric else ft.KeyboardType.TEXT,
            tooltip=f"Calculado: {table.original_row(row).get(column.key)}",
            on_change=lambda e, t=table, r=row, c=column: self._on_value(e, t, r, c),
        )

    def _refresh_summary(self, update: bool = True) -> None:
        changes = self.review.changes()
        if self._invalid:
            self.changes_text.value = "Hay valores inválidos: corrígelos para poder generar."
            self.changes_text.color = theme.ERROR
        elif changes:
            self.changes_text.value = f"{len(changes)} cambio(s) respecto a lo calculado (resaltados en naranja)."
            self.changes_text.color = theme.WARNING
        else:
            self.changes_text.value = "Sin cambios: se usarán los datos calculados."
            self.changes_text.color = theme.MUTED_LIGHT
        self.btn_generate.disabled = bool(self._invalid)
        if update:
            self.page.update()

    # ------------------------------------------------------------ eventos

    def _on_value(self, e, table: ReviewTable, row: dict, column: Column) -> None:
        control = e.control
        key = (table.key, row["_id"], column.key)
        try:
            row[column.key] = _parse(column, control.value)
        except ValueError as ex:
            self._invalid.add(key)
            control.error = str(ex)
            self._refresh_summary()
            return
        self._invalid.discard(key)
        control.error = None
        control.border_color = theme.WARNING if table.is_changed(row, column.key) else None
        self._refresh_summary()

    def _toggle_removed(self, row: dict) -> None:
        row[REMOVED] = not row.get(REMOVED)
        self._rebuild()

    def _restore_row(self, table: ReviewTable, row: dict) -> None:
        row.update({c.key: table.original_row(row).get(c.key) for c in table.columns})
        self._rebuild()

    def _restore_all(self, e) -> None:
        self.review.restore()
        self._rebuild()

    def _cancel(self, e) -> None:
        self.page.pop_dialog()
        self._on_cancel()

    def _confirm(self, e) -> None:
        if self._invalid:
            return
        self.page.pop_dialog()
        self._on_confirm(self.review)


def open_review_dialog(page: ft.Page, review: ViewReview, on_confirm, on_cancel) -> None:
    """`on_confirm(review)` recibe la revisión con los datos finales; `on_cancel()` si se cancela."""
    ReviewDialog(page, review, on_confirm, on_cancel).show()
