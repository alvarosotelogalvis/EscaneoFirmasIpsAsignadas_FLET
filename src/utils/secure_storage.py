"""Migración legada de config/clients.json y config/auth_config.json cifrados con DPAPI de
Windows (CryptProtectData/CryptUnprotectData, alcance CurrentUser).

Ambos archivos se guardan hoy en **texto plano** (ver src/config.py y src/auth_config.py): ya
no se cifra nada al escribir. Este módulo solo conserva el lado de descifrado, usado para migrar
en caliente instalaciones de una versión anterior de la app en la que alguno de los dos archivos
quedó cifrado con DPAPI — se descifra una única vez al leerlo y el propio loader lo reescribe en
texto plano de inmediato.
"""

import win32crypt


def try_decrypt(raw: bytes) -> bytes | None:
    """Intenta descifrar `raw` como si fuera DPAPI; devuelve None si no lo es o falla.

    Solo para migración en caliente de archivos que quedaron cifrados por una versión
    anterior de la app (ver `src/config.py::ClientStore.load` y
    `src/auth_config.py::AuthConfig.load`).
    """
    try:
        return win32crypt.CryptUnprotectData(raw, None, None, None, 0)[1]
    except Exception:
        return None
