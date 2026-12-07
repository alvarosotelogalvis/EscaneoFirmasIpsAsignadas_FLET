"""Cliente de la API de Trend Micro Cloud One - Workload Security."""

import time

import requests

BATCH_SIZE = 5000
# (conexión, lectura) en segundos. La lectura es el máximo de silencio del servidor mientras arma la
# respuesta: en consolas grandes (p. ej. GET /computers de Bancolombia) puede pasar de varios minutos.
# La conexión se deja corta para detectar rápido que no hay red.
DEFAULT_TIMEOUT = (15, 300)

# Máximo de reglas por petición de asignación. La API no documenta un límite, así que se usa un
# tamaño conservador; si aun así rechaza un lote por tamaño (400/413), quien llama lo parte a la mitad.
ASSIGN_BATCH_SIZE = 50
# Intentos por petición de asignación ante fallos transitorios (red, timeout, 5xx), con estas
# esperas (segundos) entre uno y otro.
ASSIGN_RETRY_DELAYS = (2, 4, 8)
# Los 429 (demasiadas peticiones) no consumen esos intentos: se respeta Retry-After hasta este tope.
MAX_RATE_LIMIT_WAITS = 10
MAX_RETRY_AFTER_SECONDS = 60

# Descarga paginada de equipos para el módulo Vuln. Management (ver `fetch_computers_ips`).
COMPUTERS_PAGE_SIZE = 1000
COMPUTERS_TIMEOUT = DEFAULT_TIMEOUT


class TrendMicroApiError(Exception):
    """Error al comunicarse con la API de Trend Micro Cloud One."""


class TrendMicroHttpError(TrendMicroApiError):
    """La API respondió con un código HTTP de error que no se resuelve reintentando."""

    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


class TrendMicroAuthError(TrendMicroHttpError):
    """401/403: API key inválida o sin permisos. Fallaría igual para todos los equipos."""


class TrendMicroConnectionError(TrendMicroApiError):
    """No hubo conexión con la API (o siguió fallando) tras agotar los reintentos."""


class OperationCancelled(Exception):
    """El usuario canceló la operación antes de que terminara."""


def _wait(seconds: float, should_cancel=None) -> None:
    """Espera interrumpible: revisa la cancelación cada medio segundo."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if should_cancel and should_cancel():
            raise OperationCancelled()
        time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))


def _retry_after_seconds(resp: requests.Response) -> float:
    try:
        return min(MAX_RETRY_AFTER_SECONDS, max(1.0, float(resp.headers.get("Retry-After", ""))))
    except ValueError:
        return 10.0


class TrendMicroClient:
    def __init__(self, api_key: str, region: str = "us-1"):
        self.api_key = api_key
        self.region = region
        self.base_url = f"https://workload.{region}.cloudone.trendmicro.com/api"

    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json",
            "api-secret-key": self.api_key,
            "api-version": "v1",
        }

    def _post(self, path: str, payload: dict) -> dict:
        resp = requests.post(f"{self.base_url}{path}", headers=self._headers(), json=payload, timeout=DEFAULT_TIMEOUT)
        if resp.status_code != 200:
            raise TrendMicroApiError(f"{path} -> HTTP {resp.status_code}: {resp.text}")
        return resp.json()

    def _get(self, path: str) -> dict:
        resp = requests.get(f"{self.base_url}{path}", headers=self._headers(), timeout=DEFAULT_TIMEOUT)
        if resp.status_code != 200:
            raise TrendMicroApiError(f"{path} -> HTTP {resp.status_code}: {resp.text}")
        return resp.json()

    def fetch_intrusion_prevention_rules(self, on_progress=None, should_cancel=None) -> dict:
        """Descarga todas las reglas de prevención de intrusiones, paginando por ID.

        `should_cancel`, si se pasa, se consulta antes de cada página; si devuelve True se
        levanta `OperationCancelled` con lo descargado hasta ese punto perdido (esta descarga
        no persiste progreso parcial, a diferencia del escaneo de recomendaciones).

        Devuelve un diccionario {rule_id: rule} con todas las reglas encontradas.
        """
        all_rules = {}
        current_id = 0

        while True:
            if should_cancel and should_cancel():
                raise OperationCancelled()
            payload = {"searchCriteria": {"idTest": "greater-than", "idValue": current_id}}
            data = self._post("/intrusionpreventionrules/search", payload)
            rules = data.get("intrusionPreventionRules", [])

            if not rules:
                break

            for rule in rules:
                all_rules[rule["ID"]] = rule

            if on_progress:
                on_progress(len(all_rules))

            if len(rules) < BATCH_SIZE:
                break

            current_id = max(rule["ID"] for rule in rules)

        return all_rules

    def fetch_computers(self) -> list:
        """Descarga la lista completa de equipos (computers) y sus reglas asignadas."""
        data = self._get("/computers")
        return data.get("computers", [])

    def fetch_computer_groups(self) -> list:
        """Descarga los grupos/filiales configurados en la consola."""
        data = self._get("/computergroups")
        return data.get("computerGroups", [])

    def fetch_ips_assignments(self, computer_id, retries: int = 3) -> dict:
        """Consulta las reglas IPS recomendadas para asignar/desasignar de un equipo.

        Reintenta hasta `retries` veces (tanto ante errores HTTP como de red) antes de
        propagar el error, ya que la API puede fallar puntualmente por equipo.
        """
        path = f"/computers/{computer_id}/intrusionprevention/assignments"
        last_error = None
        for _ in range(retries):
            try:
                return self._get(path)
            except (TrendMicroApiError, requests.RequestException) as ex:
                last_error = ex
        raise TrendMicroApiError(
            f"No se pudo consultar recomendaciones del equipo {computer_id} tras {retries} intentos: {last_error}"
        )

    def add_ips_rules_to_computer(self, computer_id, rule_ids: list[int], should_cancel=None) -> list[int] | None:
        """Agrega reglas IPS (IDs internos) a un equipo, sin quitar las que ya tiene. Una sola
        petición: quien llama se encarga de partir en lotes de `ASSIGN_BATCH_SIZE`.

        Reintenta solo lo transitorio: red/timeout/5xx hasta `len(ASSIGN_RETRY_DELAYS) + 1`
        intentos y 429 según Retry-After. Repetir es seguro (agregar una regla ya asignada no
        cambia nada). Devuelve `assignedRuleIDs` de la respuesta, para confirmar la asignación,
        o None si la respuesta no lo trae.

        Levanta `TrendMicroAuthError` (401/403), `TrendMicroHttpError` (otros 4xx, o 5xx que
        persiste), `TrendMicroConnectionError` (sin conexión tras los reintentos) u
        `OperationCancelled`.
        """
        path = f"/computers/{computer_id}/intrusionprevention/assignments"
        payload = {"ruleIDs": [int(rule_id) for rule_id in rule_ids]}
        resp = self._post_with_retry(path, payload, should_cancel=should_cancel)
        try:
            body = resp.json()
        except ValueError:
            return None
        return body.get("assignedRuleIDs") if isinstance(body, dict) else None

    def fetch_computers_ips(self, on_progress=None, should_cancel=None, expand=("intrusionPrevention",)) -> list:
        """Equipos del cliente con sus datos básicos y los módulos de `expand` (por defecto solo
        Intrusion Prevention: `intrusionPrevention.ruleIDs`), paginando por ID de
        `COMPUTERS_PAGE_SIZE` en `COMPUTERS_PAGE_SIZE`. Cada valor de `expand` va como parámetro
        repetido (la API no acepta valores separados por comas).

        A diferencia de `fetch_computers` (un único GET con todos los módulos, que en consolas
        grandes tarda más que el timeout), cada página es liviana y se reintenta por separado.
        """
        all_computers: list = []
        last_id = 0
        while True:
            payload = {
                "maxItems": COMPUTERS_PAGE_SIZE,
                "searchCriteria": {"idTest": "greater-than", "idValue": last_id},
                "sortByObjectID": True,
            }
            resp = self._post_with_retry(
                "/computers/search", payload, params={"expand": list(expand)},
                timeout=COMPUTERS_TIMEOUT, should_cancel=should_cancel,
            )
            computers = resp.json().get("computers", [])
            if not computers:
                break
            all_computers.extend(computers)
            if on_progress:
                on_progress(len(all_computers))
            if len(computers) < COMPUTERS_PAGE_SIZE:
                break
            last_id = max(c["ID"] for c in computers)
        return all_computers

    def _post_with_retry(self, path: str, payload: dict, params=None, timeout=DEFAULT_TIMEOUT, should_cancel=None):
        """POST que reintenta lo transitorio y devuelve la respuesta 200; ver los errores que
        levanta en `add_ips_rules_to_computer`."""
        attempt = 0
        rate_limit_waits = 0
        while True:
            if should_cancel and should_cancel():
                raise OperationCancelled()
            try:
                resp = requests.post(
                    f"{self.base_url}{path}", headers=self._headers(), json=payload, params=params, timeout=timeout
                )
            except requests.RequestException as ex:
                if attempt >= len(ASSIGN_RETRY_DELAYS):
                    raise TrendMicroConnectionError(
                        f"Sin conexión con Trend Micro tras {attempt + 1} intentos: {ex}"
                    ) from ex
                _wait(ASSIGN_RETRY_DELAYS[attempt], should_cancel)
                attempt += 1
                continue

            if resp.status_code == 200:
                return resp
            message = f"{path} -> HTTP {resp.status_code}: {resp.text[:300]}"
            if resp.status_code in (401, 403):
                raise TrendMicroAuthError(message, resp.status_code)
            if resp.status_code == 429 and rate_limit_waits < MAX_RATE_LIMIT_WAITS:
                _wait(_retry_after_seconds(resp), should_cancel)
                rate_limit_waits += 1
                continue
            if resp.status_code >= 500 and attempt < len(ASSIGN_RETRY_DELAYS):
                _wait(ASSIGN_RETRY_DELAYS[attempt], should_cancel)
                attempt += 1
                continue
            raise TrendMicroHttpError(message, resp.status_code)
