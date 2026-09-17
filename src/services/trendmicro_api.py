"""Cliente de la API de Trend Micro Cloud One - Workload Security."""

import requests

BATCH_SIZE = 5000
DEFAULT_TIMEOUT = 60


class TrendMicroApiError(Exception):
    """Error al comunicarse con la API de Trend Micro Cloud One."""


class OperationCancelled(Exception):
    """El usuario canceló la operación antes de que terminara."""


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
