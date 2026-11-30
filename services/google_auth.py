import os
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LEGACY_PICKLE = "token.pickle"


def _abs(path: str) -> str:
    return path if os.path.isabs(path) else os.path.join(BASE_DIR, path)


def get_token_path() -> str:
    """Ruta del token OAuth (JSON). Si el .env aún apunta a token.pickle, se usa token.json al lado."""
    token_path = _abs(os.getenv("GOOGLE_TOKEN_PATH", "token.json"))
    if token_path.endswith(".pickle"):
        token_path = token_path[: -len(".pickle")] + ".json"
    return token_path


def _migrate_legacy_pickle(token_path: str) -> Credentials | None:
    """
    Migra un token.pickle antiguo (creado por versiones previas de Cloe) a token.json.
    Solo se lee el pickle que la propia app generó dentro de la carpeta del proyecto, y se borra tras migrar.
    """
    legacy = os.path.join(os.path.dirname(token_path), _LEGACY_PICKLE)
    if not os.path.exists(legacy):
        return None
    try:
        import pickle

        with open(legacy, "rb") as f:
            creds = pickle.load(f)
        if not isinstance(creds, Credentials):
            return None
        _save_token(creds, token_path)
        os.remove(legacy)
        return creds
    except Exception:
        return None


def _save_token(creds: Credentials, token_path: str) -> None:
    fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(creds.to_json())


def get_google_credentials() -> Credentials:
    creds_path = _abs(os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json"))
    token_path = get_token_path()

    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)
    else:
        creds = _migrate_legacy_pickle(token_path)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(creds_path):
                raise FileNotFoundError(
                    f"No se encontró {creds_path}\n"
                    "Descárgalo desde: https://console.cloud.google.com\n"
                    "→ APIs & Services → Credentials → Create → OAuth 2.0 Client (Desktop app)"
                )
            flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
            creds = flow.run_local_server(port=0)
        _save_token(creds, token_path)

    return creds
