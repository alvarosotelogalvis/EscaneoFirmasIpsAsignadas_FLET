"""Envío de correos vía Microsoft Graph, usado para mandar el código OTP de acceso.

Usa las credenciales de un App Registration del tenant de Interlan (client credentials
flow) con permiso de aplicación Mail.Send sobre Microsoft Graph.
"""

import msal
import requests

from src.auth_config import AuthConfig

GRAPH_SCOPE = ["https://graph.microsoft.com/.default"]
GRAPH_SEND_MAIL_URL = "https://graph.microsoft.com/v1.0/users/{sender}/sendMail"
DEFAULT_TIMEOUT = 30


class GraphMailerError(Exception):
    """Error al enviar un correo a través de Microsoft Graph."""


class GraphMailer:
    def __init__(self, auth_config: AuthConfig, sender_email: str):
        self.sender_email = sender_email
        self._app = msal.ConfidentialClientApplication(
            auth_config.client_id,
            authority=f"https://login.microsoftonline.com/{auth_config.tenant_id}",
            client_credential=auth_config.client_secret,
        )

    def _get_token(self) -> str:
        result = self._app.acquire_token_for_client(scopes=GRAPH_SCOPE)
        if "access_token" not in result:
            error = result.get("error", "unknown_error")
            description = result.get("error_description", "sin detalle")
            raise GraphMailerError(f"No se pudo obtener token de Microsoft Graph ({error}): {description}")
        return result["access_token"]

    def send_otp_email(self, to_email: str, code: str, minutes_valid: int = 3) -> None:
        token = self._get_token()
        url = GRAPH_SEND_MAIL_URL.format(sender=self.sender_email)
        payload = {
            "message": {
                "subject": "Código de acceso - Gestor de Firmas IPS",
                "body": {
                    "contentType": "Text",
                    "content": (
                        f"Tu código de acceso es: {code}\n\n"
                        f"Vence en {minutes_valid} minutos.\n\n"
                        "Si no solicitaste este código, ignora este mensaje."
                    ),
                },
                "toRecipients": [{"emailAddress": {"address": to_email}}],
            },
            "saveToSentItems": False,
        }
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        resp = requests.post(url, headers=headers, json=payload, timeout=DEFAULT_TIMEOUT)
        if resp.status_code != 202:
            raise GraphMailerError(f"sendMail -> HTTP {resp.status_code}: {resp.text}")
