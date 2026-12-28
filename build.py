"""Genera el ejecutable de escritorio (equivalente al antiguo setup.py con PyInstaller).

Uso: python build.py
"""

import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

from src.version import APP_VERSION

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "dist" / "app" / "GestorFirmasIPS"
ATTEMPTS = 3


def force_remove(path: Path) -> None:
    """Borra un archivo o carpeta aunque tenga atributos de solo lectura.

    El proyecto y la carpeta de distribución viven en OneDrive, que deja algunas carpetas en
    solo lectura (y como marcadores, ReparsePoint): shutil.rmtree falla con "Acceso denegado".
    Se quita el atributo y se reintenta; si aun así falla, se usa Remove-Item -Force de
    PowerShell, que sí las borra. Si un archivo está ocupado (OneDrive o el antivirus revisándolo),
    se espera y se reintenta.
    """
    for wait in (0, 5, 10, 20):
        time.sleep(wait)
        if not os.path.lexists(path):
            return
        _try_remove(path)
    if os.path.lexists(path):
        raise OSError(f"No se pudo borrar {path}: ciérralo si está abierto y vuelve a intentar.")


def _try_remove(path: Path) -> None:

    def clear_readonly(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, onerror=clear_readonly)
        else:
            os.chmod(path, stat.S_IWRITE)
            path.unlink()
    except OSError:
        quoted = str(path).replace("'", "''")
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"Remove-Item -LiteralPath '{quoted}' -Recurse -Force -Confirm:$false"],
            capture_output=True,
        )


def build() -> None:
    # El paquete flet no se puede invocar con "python -m flet" (no tiene __main__.py);
    # hay que llamar al script de consola "flet" que instala pip junto al intérprete. Siempre el del
    # .venv del proyecto: con otro Python, PyInstaller mete en el .exe los paquetes que tenga
    # instalados (pandas, IPython...) aunque la app no los use, y alguna ruta pasa del límite de Windows.
    flet_cli = ROOT / ".venv" / "Scripts" / "flet.exe"
    if not flet_cli.exists():
        sys.exit("ERROR: falta el .venv del proyecto con requirements.txt, flet-cli, pyinstaller y pillow "
                 "(ver README, 'Empaquetar a ejecutable').")
    command = [
        str(flet_cli), "pack", "main.py",
        "--name", "GestorFirmasIPS",
        "--icon", "assets/logo1.png",
        # Propiedades del .exe (clic derecho > Propiedades > Detalles).
        "--product-name", "Gestor de Firmas IPS",
        "--file-description", "Gestor de Firmas IPS",
        "--company-name", "Interlan SAS",
        "--product-version", APP_VERSION,
        "--file-version", f"{APP_VERSION}.0",
        "--add-data", "assets;assets",
        # Onedir en vez de onefile: evita que el .exe se auto-extraiga a una
        # carpeta temporal distinta en cada arranque (y que el antivirus la
        # re-escanee cada vez). El resultado queda en dist/app/GestorFirmasIPS/
        # (carpeta), no en un único .exe.
        "-D",
        # Sin UPX: evita el costo de descomprimir DLLs al cargar y reduce
        # falsos positivos de antivirus con binarios comprimidos.
        # (con "=" porque argparse trata un valor que empieza con "--" como
        # una opción nueva si va separado por espacio)
        "--pyinstaller-build-args=--noupx",
        # Salida en dist/app/ (no en dist/): flet borra la carpeta de salida completa antes de
        # empaquetar, y así no se lleva otras cosas guardadas en dist/ (p. ej. versiones viejas).
        # -y: sin preguntar (para poder correrlo desde preparar_distribucion.py).
        "--distpath", "dist/app",
        "-y",
    ]
    for attempt in range(1, ATTEMPTS + 1):
        # Se borra aquí antes que flet, que usa shutil.rmtree y falla con las carpetas de OneDrive.
        force_remove(OUTPUT)
        if subprocess.run(command, cwd=ROOT).returncode == 0:
            break
        # Un "Acceso denegado" pasajero suele ser el antivirus revisando un .exe recién escrito.
        if attempt == ATTEMPTS:
            sys.exit(f"ERROR: flet pack falló {ATTEMPTS} veces; revisa el mensaje de arriba.")
        print(f"\nflet pack falló (intento {attempt} de {ATTEMPTS}); reintentando en 10 s...\n")
        time.sleep(10)

    print(
        "\nListo. El ejecutable quedó en dist/app/GestorFirmasIPS/ (carpeta, no un solo .exe).\n"
        "Para distribuir: python preparar_distribucion.py (ver README,\n"
        "seccion 'Distribuir a un companero')."
    )


if __name__ == "__main__":
    build()
