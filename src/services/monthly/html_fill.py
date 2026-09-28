"""Relleno de plantillas HTML por `id` de elemento, sin BeautifulSoup (pip no llega a PyPI detrás
del proxy corporativo, y para estas plantillas basta con ubicar la etiqueta por su id).

Equivalen a lo que hacía el portal original con `soup.find(id=...).string = ...` y
`soup.find(id=...)["style"] = ...`: el resto del documento queda byte a byte igual.
"""

import html
import re


def _find_open_tag(doc: str, element_id: str) -> re.Match:
    match = re.search(rf'<([a-zA-Z][\w-]*)\b[^>]*\bid\s*=\s*"{re.escape(element_id)}"[^>]*>', doc)
    if not match:
        raise ValueError(f"La plantilla no tiene un elemento con id '{element_id}'.")
    return match


def _find_close(doc: str, tag: str, start: int) -> int:
    """Posición de la etiqueta de cierre que corresponde a la apertura que termina en `start`,
    contando aperturas/cierres anidados del mismo tag."""
    depth = 1
    pattern = re.compile(rf"<(/?){tag}\b[^>]*>", re.IGNORECASE)
    for m in pattern.finditer(doc, start):
        if m.group(0).endswith("/>"):
            continue
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return m.start()
    raise ValueError(f"La etiqueta <{tag}> no tiene cierre en la plantilla.")


def set_text(doc: str, element_id: str, value) -> str:
    """Reemplaza el contenido del elemento `element_id` por `value` (escapado como texto)."""
    open_tag = _find_open_tag(doc, element_id)
    close_at = _find_close(doc, open_tag.group(1), open_tag.end())
    return doc[: open_tag.end()] + html.escape(str(value)) + doc[close_at:]


def set_attr(doc: str, element_id: str, attr: str, value) -> str:
    """Asigna (o reemplaza) el atributo `attr` del elemento `element_id`."""
    open_tag = _find_open_tag(doc, element_id)
    tag_text = open_tag.group(0)
    escaped = html.escape(str(value), quote=True)
    attr_re = re.compile(rf'\s{re.escape(attr)}\s*=\s*"[^"]*"')
    if attr_re.search(tag_text):
        new_tag = attr_re.sub(lambda _: f' {attr}="{escaped}"', tag_text, count=1)
    else:
        end = -2 if tag_text.endswith("/>") else -1
        new_tag = f'{tag_text[:end]} {attr}="{escaped}"{tag_text[end:]}'
    return doc[: open_tag.start()] + new_tag + doc[open_tag.end():]
