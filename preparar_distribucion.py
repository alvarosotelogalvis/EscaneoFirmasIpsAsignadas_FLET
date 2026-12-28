"""Arma la carpeta de distribución de la app para compartir con el equipo (p. ej. en OneDrive).

Uso:
    python preparar_distribucion.py                 # usa el build actual de dist/app/
    python preparar_distribucion.py --build         # recompila antes (python build.py)
    python preparar_distribucion.py --destino "D:\\otra\\ruta\\GestorFirmasIPS"

Resultado (destino por defecto: <OneDrive>\\Apps\\AppGestorFirmasIPS\\AppV<versión>):
    GestorFirmasIPS.exe, _internal\\   <- de dist\\app\\GestorFirmasIPS\\
    assets\\                           <- la app la busca junto al .exe
    config\\auth_config.json, config\\clients.json
    LEEME.txt                          <- instrucciones para los compañeros
    version.json                       <- novedades y tamaño, para el aviso de versión nueva de la app

No copia cache\\, output\\ ni config\\monthly_report.json (son de cada máquina).
Cada versión va en su propia subcarpeta; las de otras versiones no se tocan. Si se vuelve a preparar
la misma versión, se reemplaza el contenido de su carpeta. La raíz AppGestorFirmasIPS es la que se
comparte y la que abre la app ("Acerca de"); las subcarpetas heredan sus permisos.

Los permisos de "solo lectura" del recurso compartido se ponen en OneDrive (Compartir ->
"Puede ver"), no aquí: un atributo de solo lectura en los archivos viajaría con la copia de
cada compañero y la app no podría guardar su config.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from build import force_remove  # borra aunque OneDrive deje carpetas en solo lectura
from src.services.update_check import INFO_FILE, VERSION_FOLDER_PREFIX
from src.version import APP_VERSION

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist" / "app" / "GestorFirmasIPS"
EXE = DIST / "GestorFirmasIPS.exe"
CONFIG_FILES = ("auth_config.json", "clients.json")

LEEME = """\
GESTOR DE FIRMAS IPS - INSTALACIÓN
==================================

Versión {version}, preparada el {fecha}.

1. NO ejecutes la app desde esta carpeta de OneDrive. Copia la carpeta completa
   "{carpeta}" a tu disco, por ejemplo a C:\\GestorFirmasIPS\\
   (fuera de OneDrive). La app guarda cachés y reportes junto al .exe.

2. Abre GestorFirmasIPS.exe desde tu copia local. Si Windows SmartScreen lo
   bloquea: "Más información" -> "Ejecutar de todas formas".

3. Inicia sesión con tu correo corporativo; te llegará un código de 6 dígitos.
   Si no te deja entrar, pide al administrador que te agregue.

ACTUALIZAR A UNA VERSIÓN NUEVA
  Reemplaza en tu copia local: GestorFirmasIPS.exe, la carpeta _internal y la
  carpeta assets. Copia también config\\ solo si te lo indican (por ejemplo,
  cuando se agregan usuarios o clientes).

SEGURIDAD
  config\\ contiene credenciales y API keys. No reenvíes estos archivos por
  correo o chat ni los copies a carpetas compartidas con otras personas.
"""


def fail(msg: str) -> None:
    print(f"ERROR: {msg}")
    sys.exit(1)


def default_destination() -> Path:
    onedrive = os.environ.get("OneDriveCommercial") or os.environ.get("OneDrive")
    if not onedrive:
        fail("No encontré la carpeta de OneDrive; indica --destino.")
    return Path(onedrive) / "Apps" / "AppGestorFirmasIPS" / f"{VERSION_FOLDER_PREFIX}{APP_VERSION}"


def newest_source_mtime() -> float:
    files = [ROOT / "main.py", *(ROOT / "src").rglob("*.py"), *(ROOT / "assets").rglob("*")]
    return max(f.stat().st_mtime for f in files if f.is_file())


def exe_version() -> str:
    """Versión grabada en las propiedades del .exe ("" si es un build anterior a que se grabara)."""
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"(Get-Item -LiteralPath '{str(EXE).replace(chr(39), chr(39) * 2)}').VersionInfo.ProductVersion"],
        capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def release_notes() -> str:
    """La sección de APP_VERSION en CHANGELOG.md (Markdown), sin su título."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(rf"^## {re.escape(APP_VERSION)}\b[^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not match or not match.group(1).strip():
        fail(f"CHANGELOG.md no tiene los cambios de la versión {APP_VERSION}.")
    return match.group(1).strip()


def check_auth_config() -> None:
    """Valida que los hashes de integridad coincidan, sin cargar AuthConfig (que reescribe el archivo)."""
    sys.path.insert(0, str(ROOT))
    from src.auth_config import _compute_list_hash  # noqa: E402

    data = json.loads((ROOT / "config" / "auth_config.json").read_text(encoding="utf-8"))
    users, admins = data.get("authorized_users", []), data.get("admin_users", [])
    for name, items, stored in (
        ("authorized_users", users, data.get("users_hash", "")),
        ("admin_users", admins, data.get("admin_hash", "")),
    ):
        if stored and stored != _compute_list_hash(items):
            fail(f"El hash de {name} no coincide (¿editado a mano?). Corrígelo desde "
                 "'Gestionar autenticación' en la app antes de distribuir.")
    print(f"  auth_config.json: {len(users)} usuarios + {len(admins)} admins autorizados")


def check_clients() -> None:
    data = json.loads((ROOT / "config" / "clients.json").read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        fail("config/clients.json no tiene clientes (o no es plano: ábrelo una vez con la app).")
    names = [c.get("name", "?") for c in data]
    print(f"  clients.json: {len(names)} clientes ({', '.join(names)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--build", action="store_true", help="recompilar con build.py antes de copiar")
    parser.add_argument("--destino", type=Path, help="carpeta de salida (se reemplaza su contenido)")
    args = parser.parse_args()

    if args.build:
        subprocess.run([sys.executable, str(ROOT / "build.py")], cwd=ROOT, check=True)

    if not EXE.exists() or not (DIST / "_internal").is_dir():
        fail(f"No hay build en {DIST}. Ejecuta: python preparar_distribucion.py --build")
    for name in CONFIG_FILES:
        if not (ROOT / "config" / name).exists():
            fail(f"Falta config/{name}.")

    # El LEEME.txt lleva la versión: no puede decir una distinta a la del .exe que se entrega.
    built = exe_version()
    if built != APP_VERSION:
        fail(f"El build es de la versión {built or '(sin versión)'} y el código está en {APP_VERSION}. "
             "Usa --build para recompilar.")
    print(f"Versión: {APP_VERSION}")

    if newest_source_mtime() > EXE.stat().st_mtime:
        print("AVISO: hay cambios en src/ o assets/ posteriores al build. "
              "Usa --build si quieres incluirlos.")

    notes = release_notes()

    print("Validando configuración:")
    check_auth_config()
    check_clients()

    dest = (args.destino or default_destination()).resolve()
    # Su contenido se borra: nunca dentro del proyecto ni una carpeta que lo contenga.
    if dest == ROOT or dest in ROOT.parents or ROOT in dest.parents:
        fail(f"Destino no válido (debe estar fuera del proyecto): {dest}")

    if dest.is_dir() and any(p.is_dir() for p in dest.glob(f"{VERSION_FOLDER_PREFIX}*")):
        fail(f"{dest} contiene carpetas de versiones y se borrarían. Indica la subcarpeta de la versión.")

    print(f"Preparando {dest} ...")
    # Se vacía el contenido pero se conserva la carpeta, por si tiene permisos propios en OneDrive.
    dest.mkdir(parents=True, exist_ok=True)
    for item in dest.iterdir():
        force_remove(item)
    shutil.copytree(DIST, dest, dirs_exist_ok=True)
    shutil.copytree(ROOT / "assets", dest / "assets")
    (dest / "config").mkdir()
    for name in CONFIG_FILES:
        shutil.copy2(ROOT / "config" / name, dest / "config" / name)
    (dest / "LEEME.txt").write_text(
        LEEME.format(version=APP_VERSION, carpeta=dest.name, fecha=datetime.now().strftime("%Y-%m-%d %H:%M")), encoding="utf-8")

    # "bytes": la app no anuncia la versión hasta que OneDrive haya subido todo.
    size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file())
    (dest / INFO_FILE).write_text(
        json.dumps({"version": APP_VERSION, "bytes": size, "novedades": notes}, ensure_ascii=False, indent=2),
        encoding="utf-8")

    print(f"Listo: {dest} ({size / 1024 / 1024:.0f} MB)")
    print("Cuando OneDrive termine de subirla, la app avisará de la versión nueva a quienes tengan una anterior.")
    print("Hereda los permisos de la carpeta raíz: revisa que solo el equipo la vea, con permiso 'Puede ver'.")


if __name__ == "__main__":
    main()
