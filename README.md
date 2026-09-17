# Gestor de Firmas IPS

Aplicación de escritorio (Flet) para auditar las reglas de **Intrusion Prevention (IPS)** de
**Trend Micro Cloud One – Workload Security** asignadas a los equipos de cada cliente, y exportar
el resultado a Excel.

Reescritura de la app original en Tkinter (`EscaneoFirmasIPSAsignadas`), con:

- Interfaz nueva en [Flet](https://flet.dev) (Material 3, modo claro/oscuro).
- Gestión de clientes desde la propia interfaz (sin editar código ni recompilar).
- API keys fuera del código fuente, en `config/clients.json` (excluido de git).
- Caché de reglas/grupos por cliente en `cache/`.
- Reportes con fecha y hora en `output/`.
- Los equipos sin reglas asignadas ahora también aparecen en el reporte (antes se omitían).
- Acceso protegido por login con código OTP enviado al correo corporativo (`@interlan.com.co`).

## Estructura del proyecto

```
EscaneoFirmasIpsAsignadas_FLET/
├── main.py                     # Punto de entrada (ft.app)
├── build.py                    # Empaquetado a .exe (flet pack)
├── requirements.txt
├── config/
│   ├── clients.example.json    # Plantilla de ejemplo (sí se versiona)
│   ├── clients.json            # Clientes reales (NO se versiona, texto plano)
│   ├── auth_config.example.json # Plantilla de ejemplo (sí se versiona)
│   └── auth_config.json        # Credenciales del tenant + lista blanca (NO se versiona, texto plano)
├── assets/                     # Logos usados en el encabezado
├── cache/                      # rules_<cliente>.json / groups_<cliente>.json (generado)
├── output/                     # Reportes .xlsx generados (generado)
└── src/
    ├── app.py                  # Controlador principal: arma la UI y conecta acciones
    ├── config.py                # Carga/guarda clientes (Client, ClientStore)
    ├── auth_config.py            # Carga config/auth_config.json (AuthConfig)
    ├── theme.py                 # Paleta y tema visual
    ├── services/
    │   ├── trendmicro_api.py    # Cliente HTTP de la API de Trend Micro
    │   ├── report_builder.py    # Construcción de los Excel de salida
    │   ├── graph_mailer.py      # Envío del OTP por correo vía Microsoft Graph
    │   └── otp_service.py       # Generación/verificación de códigos OTP (en memoria)
    ├── ui/
    │   ├── components.py        # Tarjetas, chips y widgets reutilizables
    │   ├── log_panel.py         # Panel de actividad con historial de eventos
    │   ├── clients_dialog.py    # Diálogo para alta/baja de clientes
    │   └── login_view.py        # Pantalla de login (correo + OTP)
    └── utils/
        └── paths.py             # Resolución de rutas (dev vs. .exe empaquetado)
```

## Requisitos

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Ejecutar en desarrollo

```
python main.py
```

## Uso

1. Abre **Gestionar clientes** y agrega el nombre, la API key y la región (`us-1` por defecto)
   de cada cliente de Trend Micro Cloud One. Esto reemplaza el diccionario `clientes` que antes
   vivía hardcodeado en el código fuente.
2. Selecciona el cliente en el desplegable.
3. **1. Actualizar reglas IPS**: descarga y cachea todas las reglas de Intrusion Prevention
   (paginado automático).
4. **2. Actualizar grupos / filiales** (opcional): descarga los grupos de cómputo para que el
   reporte final incluya el nombre de la filial, no solo el `groupID` numérico.
5. **3. Generar reporte de firmas**: descarga los equipos y cruza cada uno con sus reglas
   asignadas, generando `output/ReporteFirmasIPs_<fecha>_<hora>.xlsx`.

El panel **Actividad** muestra el detalle de cada paso (éxito, advertencias o errores).

## Autenticación

Antes de llegar a la pantalla principal, la app pide iniciar sesión:

1. El usuario ingresa su correo corporativo (`@interlan.com.co`).
2. Si el correo termina en ese dominio **y** está en la lista blanca de `config/auth_config.json`
   (texto plano, ver [Seguridad](#seguridad)), se genera un código OTP de 6 dígitos y se envía
   por correo mediante Microsoft Graph. El código vence en 3 minutos; hay un botón para
   reenviarlo con un cooldown de 30 segundos y un máximo de 5 intentos de verificación por
   código.
3. El login no se recuerda entre aperturas: cada vez que se inicia la app hay que volver a
   autenticarse. El código no se guarda en disco, solo en memoria mientras la app está abierta.

### Roles: admin vs. usuario normal

Además de `authorized_users` (quién puede entrar a la app), `config/auth_config.json` tiene
`admin_users`: los correos que, además de poder entrar, tienen rol de administrador. Todo
usuario en `admin_users` **debe** estar también en `authorized_users` para poder loguearse.

Los botones **Gestionar autenticación** y **Gestionar clientes** (con las API keys de Trend
Micro) solo están habilitados para quien tiene rol admin; a un usuario normal le aparecen
deshabilitados con un tooltip indicándolo. El resto de la app (actualizar reglas, grupos,
reportes de firmas y recomendaciones) está disponible para cualquier usuario autorizado, sea
admin o no.

Igual que `authorized_users`, por ahora `admin_users` no se edita desde la app: se agrega a mano
en `config/auth_config.json`, que se guarda en texto plano (ver [Seguridad](#seguridad)), y el
cambio queda disponible en el siguiente arranque.

### Configurar `config/auth_config.json`

La primera vez, parte de `config/auth_config.example.json` y complétalo con los valores reales;
tanto la plantilla como el archivo real se guardan en texto plano, sin cifrar (ver sección
[Seguridad](#seguridad)):

```json
{
  "tenant_id": "TENANT-ID-AZURE",
  "client_id": "CLIENT-ID-APP-REGISTRATION",
  "client_secret": "CLIENT-SECRET",
  "sender_email": "notificaciones@interlan.com.co",
  "allowed_domain": "interlan.com.co",
  "authorized_users": ["usuario1@interlan.com.co", "usuario2@interlan.com.co"],
  "admin_users": ["usuario1@interlan.com.co"]
}
```

- `authorized_users` es la lista blanca de correos que pueden entrar (además de pertenecer al
  dominio `allowed_domain`).
- `admin_users` es el subconjunto de `authorized_users` con rol de administrador (ver
  [Roles: admin vs. usuario normal](#roles-admin-vs-usuario-normal)).
- `sender_email` es el buzón desde el que se enviarán los correos con el OTP.

Para rotar el `client_secret` (expira periódicamente en Azure AD), el `tenant_id` o el
`client_id` después de ese primer arranque, no hace falta editar el JSON a mano: usa el botón
**Gestionar autenticación** en la pantalla principal. `sender_email`, `allowed_domain` y la
lista `authorized_users` se muestran ahí como referencia, pero por el momento son fijos y no se
editan desde la app (se siguen editando a mano en `config/auth_config.json`, como se explica
arriba).

### App Registration en Azure AD (tenant de Interlan)

El envío del OTP usa el flujo de credenciales de cliente (client credentials) de Microsoft
Graph, por lo que se necesita una aplicación registrada en el tenant:

1. En [Azure Portal](https://portal.azure.com) → **Azure Active Directory / Entra ID** →
   **App registrations** → **New registration**, crea la app (nombre libre, ej.
   "Gestor Firmas IPS - OTP").
2. En **API permissions**, agrega **Microsoft Graph** → **Application permissions** →
   `Mail.Send`, y pide/otorga el **consentimiento de administrador** (Grant admin consent).
3. En **Certificates & secrets**, crea un **client secret** y copia su valor (solo se muestra una
   vez) en `client_secret`.
4. Copia el **Application (client) ID** en `client_id` y el **Directory (tenant) ID** en
   `tenant_id` (ambos visibles en la página **Overview** de la app).
5. (Recomendado) Como el permiso de aplicación `Mail.Send` por defecto permite enviar como
   cualquier buzón del tenant, restringe el alcance de la app a `sender_email` únicamente con una
   [Application Access Policy](https://learn.microsoft.com/graph/auth-limit-mailbox-access) en
   Exchange Online (`New-ApplicationAccessPolicy` con el `client_id` de la app y un grupo/buzón
   que solo incluya `sender_email`).

## Empaquetar a ejecutable

`flet pack` necesita `pyinstaller` y `pillow` (para convertir el ícono `.png`) además de lo que
ya trae `requirements.txt`; no son dependencias de la app en sí, solo del empaquetado, así que se
instalan aparte:

```
pip install pyinstaller pillow
python build.py
```

Genera `dist/GestorFirmasIPS/` (carpeta, modo "onedir" — usa `flet pack` / PyInstaller
internamente; empaqueta también `msal` y `pywin32`, necesarios para el login y la migración
legada de configs cifradas con DPAPI de versiones anteriores, ver [Seguridad](#seguridad)), con
`GestorFirmasIPS.exe` adentro. Se usa onedir en vez de onefile a propósito: un `.exe` de un solo
archivo se auto-extrae a una carpeta temporal distinta en cada arranque (varios segundos de
demora y un re-escaneo de antivirus cada vez); onedir arranca casi al instante porque los
archivos ya quedan descomprimidos en disco tras la primera instalación. Al distribuirlo, copia
la carpeta `dist/GestorFirmasIPS/` completa (no solo el `.exe`) y, dentro de ella, copia también
la carpeta `assets/` del proyecto junto al `.exe` (la app la busca ahí en tiempo de ejecución,
no dentro del propio bundle).

Nota: un `.exe` de PyInstaller sin firmar a veces dispara falsos positivos de antivirus/EDR
corporativo. Pruébalo primero en la máquina de un compañero antes de repartirlo a todos.

### Distribuir a un compañero (primer arranque por máquina)

`config/clients.json` y `config/auth_config.json` se guardan en texto plano (ver
[Seguridad](#seguridad)), así que distribuirlos es simple — no hay ningún cifrado atado a tu
cuenta de Windows que le impida a otra persona abrirlos en la suya:

1. Entrégale la carpeta `dist/GestorFirmasIPS/` completa (contiene `GestorFirmasIPS.exe` + las
   DLLs que necesita) + la carpeta `assets/` copiada junto al `.exe`.
2. Entrégale también `config/clients.json` y `config/auth_config.json` (a partir de
   `clients.example.json` / `auth_config.example.json` si arranca de cero), con las API keys y
   las credenciales reales del tenant, y con el correo de esa persona ya incluido en
   `authorized_users`. Envíaselos por un canal seguro (gestor de contraseñas de la empresa, o un
   zip cifrado con contraseña compartida por otro canal) — no por correo o chat tal cual, porque
   quedaría en el historial en texto plano.
3. Esa persona coloca esos dos archivos en `config/` (junto al `.exe`) y abre la app.

Después de este primer arranque, para rotar el `client_secret` del tenant o agregar/editar
clientes, cada persona usa **Gestionar autenticación** / **Gestionar clientes** directamente
desde la app — ya no hace falta tocar los archivos a mano en su máquina.

## Seguridad

`config/clients.json` y `config/auth_config.json` contienen secretos reales (API keys y el
client secret del App Registration, respectivamente) y **no deben subirse a git ni compartirse
fuera del equipo**. Ambos ya están excluidos en `.gitignore`. Si vas a versionar este proyecto en
un repositorio compartido, verifica antes de tu primer `git add` que ninguno de los dos quede
incluido.

Ambos se guardan **en texto plano**, a propósito: así cualquiera de los dos se puede editar o
copiar a mano entre máquinas sin quedar atado a ninguna cuenta de Windows en particular (a
diferencia de un cifrado con DPAPI, que solo lo puede leer la cuenta que lo generó, en esa misma
máquina). No hay cifrado en disco que los respalde, así que toda la protección depende de
mantenerlos fuera de git y de compartirlos solo por canales seguros, como se indica arriba.

Si alguno de los dos archivos quedó cifrado con DPAPI por una versión anterior de la app (antes
de este cambio), la primera vez que se lea se descifra automáticamente y se reescribe en texto
plano en el mismo lugar — no hace falta ninguna acción manual para migrarlo.
