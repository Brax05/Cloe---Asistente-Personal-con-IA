"""
Módulo 5: Terminal segura de Linux para Cloe.

Política de seguridad (3 niveles):
  - BLOCKED: comandos catastróficos (formatear discos, borrar el sistema o el HOME...). Nunca se ejecutan.
  - SAFE:    SOLO comandos de una lista blanca de consulta/lectura (ls, du, ps, ss, git status...).
  - CONFIRM: todo lo demás. Se prepara el comando y se ejecuta únicamente si el usuario lo autoriza
             explícitamente en su siguiente mensaje (ver services/confirmation.py).

Los borrados se hacen siempre enviando a la papelera (gio trash) y siempre requieren autorización.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shlex
import shutil
import subprocess
from typing import Callable

from services import confirmation

HOME_DIR = os.path.expanduser("~")
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Variables con secretos que nunca se pasan a los comandos (evita que `echo $GROQ_API_KEY`
# termine en la respuesta del LLM o en un proveedor en la nube).
_SECRET_ENV_VARS = (
    "GROQ_API_KEY", "GEMINI_API_KEY", "SPOTIFY_CLIENT_SECRET", "SPOTIFY_CLIENT_ID",
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
)


def pop_last_terminal_card() -> dict | None:
    """Extrae y limpia la última tarjeta visual (terminal o autorización) para la GUI."""
    return confirmation.pop_last_card()


def get_pending_command() -> dict | None:
    """Devuelve el comando de terminal que espera autorización, si existe."""
    pending = confirmation.get_pending()
    if pending is None or pending.kind != "terminal":
        return None
    return {"command": pending.summary}


_USER_FOLDERS = {
    "descargas": ["Descargas", "Downloads"],
    "downloads": ["Descargas", "Downloads"],
    "documentos": ["Documentos", "Documents"],
    "documents": ["Documentos", "Documents"],
    "escritorio": ["Escritorio", "Desktop"],
    "desktop": ["Escritorio", "Desktop"],
    "imagenes": ["Imágenes", "Imagenes", "Pictures"],
    "imágenes": ["Imágenes", "Imagenes", "Pictures"],
    "pictures": ["Imágenes", "Imagenes", "Pictures"],
    "musica": ["Música", "Musica", "Music"],
    "música": ["Música", "Musica", "Music"],
    "videos": ["Vídeos", "Videos"],
    "vídeos": ["Vídeos", "Videos"],
}


def _resolve_user_folder(folder_hint: str) -> str:
    """Resuelve nombres comunes de carpetas de usuario en español/inglés a su ruta real en Linux."""
    low = folder_hint.strip().lower()
    for key, names in _USER_FOLDERS.items():
        if key in low:
            for name in names:
                full = os.path.join(HOME_DIR, name)
                if os.path.isdir(full):
                    return full
            return os.path.join(HOME_DIR, names[0])
    return HOME_DIR


def _protected_dirs() -> set[str]:
    """Carpetas que nunca se pueden borrar completas (se calcula en cada llamada por si cambia HOME_DIR)."""
    dirs = {
        "/", "/home", "/root", "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/var",
        "/boot", "/opt", "/srv", "/tmp", "/dev", "/proc", "/sys",
        HOME_DIR, PROJECT_DIR,
    }
    for names in _USER_FOLDERS.values():
        for name in names:
            dirs.add(os.path.join(HOME_DIR, name))
    for hidden in (".ssh", ".gnupg", ".config", ".local", ".mozilla"):
        dirs.add(os.path.join(HOME_DIR, hidden))
    return {os.path.realpath(d) for d in dirs}


def _is_protected_path(path: str) -> bool:
    """True si la ruta es una carpeta protegida o contiene alguna (p.ej. un padre del proyecto)."""
    real = os.path.realpath(os.path.expanduser(path))
    protected = _protected_dirs()
    if real in protected:
        return True
    prefix = real.rstrip("/") + "/"
    return any(p.startswith(prefix) for p in protected)


# ── Detección de Intención de Terminal ────────────────────────────────────────

_TERMINAL_INTENT_PATTERNS = [
    r"\b(?:en\s+la\s+terminal|por\s+terminal|usa\s+la\s+terminal|desde\s+la\s+terminal|"
    r"en\s+la\s+consola|ejecuta\s+el\s+comando|corre\s+el\s+comando|ejecuta\s+en\s+bash|"
    r"comando\s+de\s+linux|ejecutar\s+comando)\b",
    r"\b(?:qu[eé]\s+archivos\s+hay|lista\s+(?:los\s+)?archivos|mostrar\s+archivos|"
    r"listar\s+carpeta|qu[eé]\s+hay\s+en\s+mi\s+carpeta|ver\s+archivos\s+de)\b",
    r"\b(?:crea\s+una\s+carpeta|crear\s+carpeta|crea\s+un\s+directorio|"
    r"crea\s+un\s+archivo|crear\s+archivo)\b",
    r"\b(?:busca\s+(?:el\s+)?archivo|buscar\s+archivo|encuentra\s+(?:el\s+)?archivo)\b",
    r"\b(?:qu[eé]\s+puertos\s+est[aá]n\s+abiertos|puertos\s+en\s+uso|mi\s+direcci[oó]n\s+ip|"
    r"cu[aá]l\s+es\s+mi\s+ip|qu[eé]\s+procesos\s+consumen|procesos\s+activos|"
    r"cu[aá]nto\s+pesa\s+la\s+carpeta|espacio\s+de\s+la\s+carpeta)\b",
    r"\b(?:haz\s+un\s+git\s+|ejecuta\s+git\s+|estado\s+de\s+git|git\s+status|git\s+log)\b",
]

_LOCATION_RE = re.compile(
    r"\s+(?:en|de|del|desde)\s+(?:mi\s+|mis\s+|el\s+|la\s+|las\s+)?"
    r"(escritorio|descargas|documentos|im[aá]genes|m[uú]sica|v[ií]deos|downloads|desktop|documents|pictures)\b",
    re.IGNORECASE,
)

# Petición de borrado: el verbo tiene que ir en imperativo AL INICIO del mensaje.
# Así "¿cómo elimino duplicados de una lista?" o "elimina los espacios de este texto" no son borrados.
_DELETE_REQUEST_RE = re.compile(
    r"^\s*(?:(?:oye|hey|hola)[\s,]+)?(?:cloe[\s,:]+)?(?:por\s+favor[\s,]+)?"
    r"(?:(?:puedes|podr[ií]as)\s+)?"
    r"(?:b[oó]rr(?:a|ar|ame|en)|elimin(?:a|ar|ame|en)|quita(?:r)?|remueve|"
    r"manda\s+a\s+la\s+papelera|env[ií]a\s+a\s+la\s+papelera)\s+"
    r"(?P<rest>.+?)\s*[.!?]*$",
    re.IGNORECASE,
)

_DELETE_NOUN_RE = re.compile(
    r"^(?:(?:la|el|los|las|un|una|mi|mis|esa|ese|esta|este)\s+)?"
    r"(?:carpetas?|directorios?|archivos?|ficheros?)\s+"
    r"(?:(?:de|del|llamad[ao]s?|que\s+se\s+llama)\s+)?",
    re.IGNORECASE,
)


def _parse_delete_request(text: str) -> tuple[str, str] | None:
    """
    Devuelve (nombre_objetivo, carpeta_hint) si el mensaje es una orden clara de borrar
    un archivo o carpeta; None en cualquier otro caso.
    """
    m = _DELETE_REQUEST_RE.match(text or "")
    if not m:
        return None
    rest = m.group("rest").strip()

    where_hint = ""
    m_where = _LOCATION_RE.search(" " + rest)
    if m_where:
        where_hint = m_where.group(1)
        rest = (" " + rest)[: m_where.start()].strip()

    has_noun = bool(_DELETE_NOUN_RE.match(rest))
    rest = _DELETE_NOUN_RE.sub("", rest, count=1).strip().strip("'\"` ")
    looks_like_file = bool(re.search(r"[/\\]|\.[a-z0-9]{1,5}$", rest, re.IGNORECASE))

    if not rest or not (has_noun or where_hint or looks_like_file):
        return None
    if len(rest.split()) > 5:
        return None
    return rest, where_hint


def is_terminal_request(user_text: str) -> bool:
    """Detecta si el usuario le está pidiendo a Cloe realizar una acción en la terminal de Linux."""
    text = (user_text or "").strip()
    if not text:
        return False
    low = text.lower()
    if low.startswith(("terminal:", "bash:", "cmd:", "comando:")):
        return True
    if _parse_delete_request(text) is not None:
        return True
    return any(re.search(pat, low, re.IGNORECASE) for pat in _TERMINAL_INTENT_PATTERNS)


def _find_delete_candidates(name_hint: str, where_hint: str = "") -> list[str]:
    """
    Busca el archivo o carpeta a borrar. Prioriza coincidencias exactas; si no, acepta nombres que
    CONTENGAN lo que dijo el usuario (mín. 4 letras). Nunca devuelve carpetas protegidas.
    """
    q = name_hint.strip()
    q_low = q.lower()
    if not q_low:
        return []

    if where_hint:
        search_dirs = [_resolve_user_folder(where_hint)]
    else:
        search_dirs = [
            _resolve_user_folder("escritorio"),
            _resolve_user_folder("descargas"),
        ]

    # Ruta explícita (~/algo o /ruta/algo)
    if "/" in q:
        explicit = os.path.expanduser(q)
        if os.path.isabs(explicit) and os.path.exists(explicit) and not _is_protected_path(explicit):
            return [explicit]
        return []

    exact: list[str] = []
    fuzzy: list[str] = []
    for d in search_dirs:
        if not os.path.isdir(d):
            continue
        try:
            items = sorted(os.listdir(d))
        except OSError:
            continue
        for item in items:
            cand = os.path.join(d, item)
            if _is_protected_path(cand):
                continue
            low = item.lower()
            stem = os.path.splitext(low)[0]
            if q_low in (low, stem):
                exact.append(cand)
            elif q_low in ("prueba", "pruebas") and re.search(r"(?:^|[\s_\-.])pruebas?(?:$|[\s_\-.])", low):
                fuzzy.append(cand)
            elif q_low in ("test", "tests") and re.search(r"(?:^|[\s_\-.])tests?(?:$|[\s_\-.])", low):
                fuzzy.append(cand)
            elif len(q_low) >= 4 and q_low in low:
                fuzzy.append(cand)
    return exact or fuzzy


# ── Clasificador de Seguridad de 3 Niveles (SAFE / CONFIRM / BLOCKED) ─────────

# Nivel 1: comandos catastróficos -> BLOQUEADOS SIEMPRE
_BLOCKED_REGEXES: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"\b(?:mkfs(?:\.\w+)?|wipefs|fdisk|parted|sfdisk|gdisk|shred)\b", re.I),
        "Formatear, particionar o destruir discos/particiones está estrictamente prohibido.",
    ),
    (
        re.compile(r"\bdd\b.*\bof\s*=\s*/dev/", re.I),
        "Escribir directamente sobre dispositivos de bloque (/dev/*) está prohibido.",
    ),
    (
        re.compile(r":\s*\(\s*\)\s*\{.*:\s*\|\s*:.*\}", re.I),
        "Las bombas fork están bloqueadas por seguridad.",
    ),
    (
        re.compile(r"--no-preserve-root", re.I),
        "Borrado de raíz del sistema bloqueado.",
    ),
    (
        re.compile(r"\b(?:curl|wget)\b[^|]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b", re.I),
        "Descargar scripts de internet y ejecutarlos a ciegas en shell está bloqueado por seguridad.",
    ),
    (
        re.compile(r"\b(?:shutdown|reboot|poweroff|halt|init\s+[06]|systemctl\s+(?:poweroff|reboot|halt))\b", re.I),
        "Apagar o reiniciar el equipo desde la terminal automática está bloqueado.",
    ),
    (
        re.compile(r">\s*/dev/(?:sd[a-z]|nvme\d|mmcblk\d|hd[a-z])", re.I),
        "Redirección destructiva hacia dispositivos del sistema bloqueada.",
    ),
    (
        re.compile(r"\b(?:chmod|chown|chgrp)\s+(?:-\w+\s+)*-\w*R\w*\s+(?:\S+\s+)?/(?:\s|$)", re.I),
        "Cambiar permisos o propietarios recursivamente en la raíz (/) está prohibido.",
    ),
]

# Comandos que borran: cualquier argumento que apunte a una carpeta protegida -> BLOCKED
_DELETE_COMMANDS = {"rm", "rmdir", "unlink", "trash", "trash-put", "gio"}

# Nivel 3: lista blanca de comandos de consulta/lectura que se ejecutan sin preguntar
_SAFE_COMMANDS = {
    "ls", "pwd", "whoami", "id", "hostname", "uname", "date", "uptime", "df", "du", "free",
    "ps", "ss", "netstat", "ip", "lsblk", "lscpu", "lsusb", "lspci", "cat", "head", "tail",
    "wc", "grep", "egrep", "fgrep", "rg", "tree", "stat", "file", "find", "which", "whereis",
    "echo", "printf", "sort", "uniq", "cut", "column", "nproc", "sensors", "top", "git",
    "mkdir", "basename", "dirname", "realpath", "readlink", "nl", "diff", "md5sum",
    "sha256sum", "true", "false", "test", "locate", "nvidia-smi", "lsof", "pgrep", "less",
}

_FIND_DANGEROUS = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
_GIT_READONLY = {"status", "log", "diff", "show", "rev-parse", "describe", "shortlog", "blame", "ls-files"}
_IP_MUTATING = {"set", "add", "del", "delete", "flush", "change", "replace", "append"}

# Rutas con credenciales: leerlas mandaría secretos al LLM (posiblemente en la nube)
_SENSITIVE_PATH_RE = re.compile(
    r"(?:\.ssh\b|\.gnupg\b|(?:^|[\s/='\"])\.env\b|token\.(?:pickle|json)|credentials\.json|/etc/shadow|"
    r"\.password-store|keyrings?\b|\.netrc|\.aws\b|\.kube\b|id_rsa|id_ed25519)",
    re.IGNORECASE,
)

# Motivos legibles para pedir autorización
_CONFIRM_REASONS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(?:^|[;&|]\s*)(?:sudo|su|pkexec|doas)\b", re.I), "Usa privilegios de administrador (sudo/root)."),
    (re.compile(r"(?:^|[;&|]\s*)(?:rm|rmdir|unlink|trash|trash-put)\b|\bgio\s+trash\b|\bfind\b.*-delete", re.I),
     "Elimina archivos o carpetas."),
    (re.compile(r"(?:^|[;&|]\s*)(?:mv|cp|rsync)\b", re.I), "Mueve, copia o sobrescribe archivos."),
    (re.compile(
        r"\b(?:apt|apt-get|dpkg|snap|flatpak|pacman|dnf|yum|zypper)\s+"
        r"(?:install|remove|purge|upgrade|dist-upgrade|autoremove|-S|-R)\b"
        r"|\b(?:pip|pip3|npm|pnpm|yarn|cargo)\s+(?:install|uninstall|remove|add)\b", re.I),
     "Instala, actualiza o desinstala paquetes."),
    (re.compile(r"\b(?:kill|pkill|killall)\b|\bsystemctl\s+(?:stop|restart|disable|mask|start|enable)\b", re.I),
     "Detiene o modifica procesos o servicios."),
    (re.compile(r"\b(?:chmod|chown|chgrp|truncate|sed\s+-i)\b", re.I), "Modifica permisos o edita archivos."),
    (re.compile(r"\bgit\b", re.I), "Modifica el repositorio Git."),
    (re.compile(r"\b(?:python3?|node|perl|ruby|bash|sh|zsh|xargs|eval|exec|source)\b", re.I),
     "Ejecuta código o scripts arbitrarios."),
]

_SHELL_OPERATORS = {"|", "||", "&&", ";", ";;", "&", "(", ")", "\n"}


def _tokenize(cmd: str) -> list[str] | None:
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        return list(lex)
    except ValueError:
        return None


def _split_segments(tokens: list[str]) -> tuple[list[list[str]], set[str]]:
    """Separa los tokens en comandos simples y devuelve también los operadores usados."""
    segments: list[list[str]] = [[]]
    ops: set[str] = set()
    for tok in tokens:
        if tok in _SHELL_OPERATORS or (tok and set(tok) <= set("|&;()<>") and tok not in ("<",)):
            ops.add(tok)
            if tok not in ("<", ">", ">>"):
                segments.append([])
            continue
        segments[-1].append(tok)
    return [s for s in segments if s], ops


def _expand_path_arg(arg: str) -> str:
    arg = arg.replace("$HOME", HOME_DIR).replace("${HOME}", HOME_DIR)
    if arg.startswith("~"):
        arg = os.path.expanduser(arg)
    if not os.path.isabs(arg):
        # Los comandos se ejecutan con cwd=HOME: "rm -rf *" o "rm -rf ." apuntan al HOME completo.
        arg = os.path.join(HOME_DIR, arg)
    return arg


def _delete_targets_protected(segment: list[str]) -> bool:
    """True si un comando de borrado apunta a una carpeta protegida (o a todo su contenido con *)."""
    name = os.path.basename(segment[0])
    args = segment[1:]
    if name == "sudo" and args:
        return _delete_targets_protected(args)
    if name not in _DELETE_COMMANDS:
        return False
    if name == "gio":
        if not args or args[0] != "trash":
            return False
        args = args[1:]
    for arg in args:
        if arg.startswith("-"):
            continue
        path = _expand_path_arg(arg)
        base = path.rstrip("*").rstrip("/") or "/"
        if _is_protected_path(base):
            return True
        if any(ch in path for ch in "*?["):
            # Comodines: revisar a qué rutas reales se expandirían (p.ej. ~/Escr* -> ~/Escritorio)
            if any(_is_protected_path(p) for p in glob.glob(path)):
                return True
    return False


def _segment_is_safe(segment: list[str]) -> bool:
    name = os.path.basename(segment[0])
    args = segment[1:]
    if "=" in segment[0]:  # VAR=valor comando ...
        return False
    if name not in _SAFE_COMMANDS:
        return False
    if name == "find" and any(a in _FIND_DANGEROUS for a in args):
        return False
    # Opciones que hacen que un comando "de lectura" escriba archivos
    if any(a.startswith("--output") for a in args):
        return False
    if name in ("sort", "tree") and any(a == "-o" or (a.startswith("-o") and name == "sort") for a in args):
        return False
    if name == "uniq" and len([a for a in args if not a.startswith("-")]) > 1:
        return False
    if name == "git":
        sub = next((a for a in args if not a.startswith("-")), "")
        if sub in _GIT_READONLY:
            return True
        if sub == "branch":
            return all(a in ("branch", "-a", "-r", "-v", "-vv", "--show-current", "--list") for a in args)
        if sub == "remote":
            return all(a in ("remote", "-v") for a in args)
        return False
    if name == "ip" and any(a in _IP_MUTATING for a in args):
        return False
    if name == "top" and not any(a.startswith("-b") for a in args):
        return False  # top interactivo se quedaría colgado
    if name == "less":
        return False  # interactivo
    return True


def classify_command_safety(command: str) -> tuple[str, str]:
    """
    Evalúa un comando de terminal y devuelve:
      - ("BLOCKED", motivo) -> Prohibido, jamás se ejecuta.
      - ("CONFIRM", motivo) -> Requiere autorización explícita del usuario.
      - ("SAFE", motivo)    -> Comando de consulta de la lista blanca; se ejecuta directamente.
    """
    cmd = (command or "").strip()
    if not cmd:
        return "BLOCKED", "Comando vacío."

    for pattern, reason in _BLOCKED_REGEXES:
        if pattern.search(cmd):
            return "BLOCKED", reason

    tokens = _tokenize(cmd)
    if tokens is None:
        return "CONFIRM", "No pude analizar el comando con seguridad (comillas sin cerrar)."
    segments, ops = _split_segments(tokens)

    for seg in segments:
        if _delete_targets_protected(seg):
            return "BLOCKED", (
                "Borrar el sistema, tu carpeta personal, tus carpetas principales (Documentos, Escritorio, "
                "Descargas...) o el propio proyecto de Cloe está estrictamente prohibido."
            )

    def _confirm(default_reason: str) -> tuple[str, str]:
        for pattern, reason in _CONFIRM_REASONS:
            if pattern.search(cmd):
                return "CONFIRM", reason
        return "CONFIRM", default_reason

    if any(s in cmd for s in ("$(", "`", "<(", ">(")):
        return _confirm("Usa sustitución de comandos, que no puedo revisar con seguridad.")

    without_devnull = re.sub(r"\d*>>?\s*/dev/null|\d*>&\d", "", cmd)
    if ">" in without_devnull:
        return _confirm("Escribe o sobrescribe un archivo con una redirección (>).")

    if "&" in ops or "(" in ops or ")" in ops:
        return _confirm("Usa procesos en segundo plano o subshells.")

    if _SENSITIVE_PATH_RE.search(cmd):
        return "CONFIRM", "Accede a archivos con credenciales o claves privadas."

    if not segments:
        return "BLOCKED", "Comando vacío."

    for seg in segments:
        if not _segment_is_safe(seg):
            return _confirm("No es un comando de solo lectura de la lista segura.")

    return "SAFE", "Comando seguro de consulta o lectura."


# ── Ejecutor Controlado de Comandos ───────────────────────────────────────────

def execute_terminal_command(command: str, timeout: int = 12) -> dict:
    """Ejecuta un comando en bash con límite de tiempo y captura stdout/stderr sin colgar la GUI."""
    env = {k: v for k, v in os.environ.items() if k not in _SECRET_ENV_VARS}
    env["PAGER"] = "cat"
    env["GIT_PAGER"] = "cat"
    env["DEBIAN_FRONTEND"] = "noninteractive"

    cwd = PROJECT_DIR if re.search(r"(?:^|[;&|]\s*)git\b", command) else HOME_DIR
    try:
        proc = subprocess.run(
            ["bash", "-c", command],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        combined = stdout if stdout else stderr
        if stdout and stderr:
            combined = f"{stdout}\n{stderr}"
        if not combined:
            combined = "(Comando ejecutado correctamente sin salida en texto)"
        if len(combined) > 2600:
            combined = combined[:2600] + "\n... [salida truncada]"
        return {"ok": proc.returncode == 0, "returncode": proc.returncode, "output": combined, "cwd": cwd}
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "returncode": -1,
            "output": f"Tiempo límite agotado ({timeout}s). El comando tardó demasiado o esperaba entrada interactiva.",
            "cwd": cwd,
        }
    except Exception as exc:
        return {"ok": False, "returncode": -1, "output": f"Error al ejecutar comando: {exc}", "cwd": cwd}


# ── Traductor Rápido + Planificador IA de Comandos ────────────────────────────

def _delete_command_for(path: str) -> str:
    """Envía a la papelera si es posible (recuperable); si no, rm -rf. Siempre requiere autorización."""
    if shutil.which("gio"):
        return f"gio trash -- {shlex.quote(path)}"
    return f"rm -rf -- {shlex.quote(path)}"


def _fast_rule_translate(user_text: str) -> tuple[str, str] | str | None:
    """
    Traduce peticiones frecuentes de terminal de forma instantánea y determinista.
    Devuelve (comando, explicación), o un str con una nota de sistema si no hay nada que ejecutar
    (p.ej. el archivo a borrar no existe o es ambiguo), o None si no aplica.
    """
    text = (user_text or "").strip()
    low = text.lower()

    # Prefijo directo: "terminal: ls -la" o comando entre backticks: ejecuta `ls -la`
    m_bt = re.search(r"(?:ejecuta|corre|terminal:?|comando:?)\s*`([^`]+)`", text, re.I)
    if m_bt:
        cmd = m_bt.group(1).strip()
        return cmd, f"Ejecutar `{cmd}`"

    for prefix in ("terminal:", "bash:", "cmd:", "comando:"):
        if low.startswith(prefix):
            cmd = text[len(prefix):].strip()
            if cmd:
                return cmd, f"Ejecutar `{cmd}`"

    # Borrar / eliminar carpeta o archivo (solo órdenes claras)
    delete_req = _parse_delete_request(text)
    if delete_req is not None:
        target_name, where_hint = delete_req
        candidates = _find_delete_candidates(target_name, where_hint)
        if not candidates:
            return (
                f"[Sistema - Terminal Linux]: No encontré ningún archivo o carpeta llamado \"{target_name}\" "
                "que se pueda borrar (busqué en Escritorio y Descargas; las carpetas del sistema y personales "
                "están protegidas). No se ejecutó nada. Pídele al usuario el nombre exacto o la ruta."
            )
        if len(candidates) > 1:
            listado = "\n".join(f"- {c}" for c in candidates[:8])
            return (
                f"[Sistema - Terminal Linux]: Hay varias coincidencias para \"{target_name}\" y no voy a adivinar "
                f"cuál borrar:\n{listado}\nNo se ejecutó nada. Pregúntale al usuario cuál quiere eliminar exactamente."
            )
        path = candidates[0]
        return _delete_command_for(path), f"Enviar a la papelera {path}"

    # Listar archivos de una carpeta común
    if re.search(r"\b(?:qu[eé]\s+archivos\s+hay|lista\s+(?:los\s+)?archivos|ver\s+archivos|qu[eé]\s+hay\s+en)\b", low):
        for hint in _USER_FOLDERS:
            if hint in low:
                path = _resolve_user_folder(hint)
                return f"ls -lh {shlex.quote(path)} | head -n 35", f"Listar archivos en {path}"
        if "proyecto" in low or "cloe" in low or re.search(r"\baqu[ií]\b", low):
            return f"ls -lh {shlex.quote(PROJECT_DIR)} | head -n 35", f"Listar archivos del proyecto ({PROJECT_DIR})"
        return f"ls -lh {shlex.quote(HOME_DIR)} | head -n 35", f"Listar archivos en tu carpeta personal ({HOME_DIR})"

    # Crear carpeta
    m_mkdir = re.search(
        r"\b(?:crea\s+una\s+carpeta|crear\s+carpeta|crea\s+un\s+directorio)\s+"
        r"(?:llamad[ao]\s+)?['\"]?([\w\-\.]+)['\"]?"
        r"(?:\s+en\s+(?:mi\s+|el\s+|la\s+)?(escritorio|descargas|documentos|imagenes|imágenes|home|carpeta\s+personal))?",
        text,
        re.I,
    )
    if m_mkdir:
        folder_name = m_mkdir.group(1).strip()
        if folder_name in (".", ".."):
            return None
        where_hint = m_mkdir.group(2) or ""
        base_dir = _resolve_user_folder(where_hint) if where_hint else HOME_DIR
        target_path = os.path.join(base_dir, folder_name)
        return f"mkdir -p {shlex.quote(target_path)} && ls -ld {shlex.quote(target_path)}", f"Crear carpeta {target_path}"

    if re.search(r"\b(?:puertos\s+abiertos|puertos\s+en\s+uso|qu[eé]\s+puertos)\b", low):
        return "ss -tuln | head -n 25", "Ver puertos de red abiertos (ss -tuln)"

    if re.search(r"\b(?:cu[aá]l\s+es\s+mi\s+ip|mi\s+direcci[oó]n\s+ip)\b", low):
        return "ip -brief addr show", "Consultar direcciones IP de red"

    if re.search(r"\b(?:qu[eé]\s+procesos\s+consumen|procesos\s+que\s+m[aá]s\s+consumen|top\s+procesos)\b", low):
        return "ps aux --sort=-%mem | head -n 11", "Ver los 10 procesos con mayor uso de RAM/CPU"

    if re.search(r"\b(?:git\s+status|estado\s+de\s+git|haz\s+un\s+git\s+status)\b", low):
        return "git status -s && git branch --show-current", "Consultar estado del repositorio Git"

    return None


def plan_command_with_llm(user_text: str, llm_call_fn: Callable[[str], str]) -> tuple[str, str] | None:
    """Usa el LLM activo para traducir una petición en lenguaje natural a un comando Linux."""
    folders_info = [
        os.path.join(HOME_DIR, label)
        for label in ("Descargas", "Documentos", "Escritorio", "Imágenes", "Música", "Vídeos")
        if os.path.isdir(os.path.join(HOME_DIR, label))
    ]
    prompt = (
        "Convierte la solicitud del usuario en UN ÚNICO comando de terminal Linux (bash) no interactivo.\n"
        f"- Directorio personal del usuario (HOME): {HOME_DIR}\n"
        f"- Carpetas existentes del usuario: {', '.join(folders_info) if folders_info else HOME_DIR}\n"
        f"- Directorio del proyecto Cloe: {PROJECT_DIR}\n"
        "- Reglas:\n"
        "  1. NO uses comandos interactivos (nano, vim, top sin -bn1, htop, less, man).\n"
        "  2. Para borrar usa `gio trash` en lugar de `rm`.\n"
        "  3. Escribe exactamente lo que pidió el usuario; un filtro de seguridad decidirá si se ejecuta.\n"
        "  4. Responde ÚNICAMENTE con un objeto JSON válido con las claves \"command\" y \"explanation\", sin texto adicional ni bloques markdown.\n\n"
        f"Solicitud del usuario: {user_text}\n"
        "JSON:"
    )
    try:
        raw = llm_call_fn(prompt) or ""
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if not m:
            return None
        data = json.loads(m.group(0))
        cmd = str(data.get("command", "") or "").strip()
        exp = str(data.get("explanation", "") or "Ejecutar comando en terminal").strip()
        if cmd:
            return cmd, exp
    except Exception:
        pass
    return None


# ── Manejador Principal para el Loop de Chat ──────────────────────────────────

def _result_note(header: str, cmd: str, explanation: str, res: dict, closing: str) -> str:
    return (
        f"[Sistema - Terminal Linux ({header})]:\n"
        f"- Comando ejecutado: `{cmd}` ({explanation})\n"
        f"- Código de salida: {res['returncode']}\n"
        f"- Salida real de la terminal:\n```\n{res['output']}\n```\n"
        f"{closing}"
    )


def _make_authorized_executor(cmd: str, explanation: str) -> Callable[[], str]:
    def _run() -> str:
        # Re-verificar por si acaso: un comando bloqueado jamás se ejecuta, ni autorizado.
        tier, reason = classify_command_safety(cmd)
        if tier == "BLOCKED":
            return f"[Sistema - Terminal Linux]: El comando `{cmd}` está bloqueado ({reason}). No se ejecutó."
        res = execute_terminal_command(cmd)
        status_icon = "✅" if res["ok"] else "⚠️"
        confirmation.set_card({
            "kind": "terminal_result",
            "title": f"{status_icon} Terminal (Autorizado): {cmd[:48]}",
            "subtitle": res["output"][:140],
            "command": cmd,
        })
        return _result_note(
            "AUTORIZADO POR EL USUARIO Y EJECUTADO", cmd, explanation, res,
            "Explica al usuario el resultado de forma breve y clara.",
        )
    return _run


def handle_terminal_intent(
    user_text: str,
    llm_call_fn: Callable[[str], str] | None = None,
    command: str | None = None,
) -> str | None:
    """
    Gestiona nuevas solicitudes de terminal en Linux con política de seguridad de 3 niveles.
    (Las respuestas de autorización se resuelven antes, en services.confirmation.resolve_pending).

    command: comando ya propuesto (p.ej. por el modo llamada). Se salta la detección de intención,
    pero pasa por el MISMO clasificador de seguridad y la misma autorización.
    """
    if command and command.strip():
        planned: tuple[str, str] | str | None = (command.strip(), user_text.strip() or f"Ejecutar `{command.strip()}`")
    else:
        if not is_terminal_request(user_text):
            return None
        planned = _fast_rule_translate(user_text)
        if planned is None and llm_call_fn is not None:
            planned = plan_command_with_llm(user_text, llm_call_fn)
    if planned is None:
        return None
    if isinstance(planned, str):
        return planned

    cmd, explanation = planned
    return process_planned_command(cmd, explanation)


def process_planned_command(cmd: str, explanation: str) -> str:
    """Aplica la política de 3 niveles a un comando concreto y devuelve la nota para el LLM."""
    tier, safety_reason = classify_command_safety(cmd)

    if tier == "BLOCKED":
        confirmation.set_card({
            "kind": "terminal_result",
            "title": "🛡️ Comando Bloqueado por Seguridad",
            "subtitle": f"Bloqueado: {cmd[:60]} — {safety_reason}",
            "command": cmd,
        })
        return (
            f"[Sistema - Escudo de Seguridad de Terminal Linux]:\n"
            f"- Comando solicitado: `{cmd}`\n"
            f"- Estado: **BLOQUEADO PERMANENTEMENTE**\n"
            f"- Motivo de seguridad: {safety_reason}\n"
            "Dile al usuario con firmeza pero con cariño que tu protocolo de seguridad prohíbe ejecutar comandos "
            "destructivos o peligrosos para su sistema o sus carpetas personales."
        )

    if tier == "CONFIRM":
        confirmation.set_pending(
            confirmation.PendingAction(
                kind="terminal",
                summary=cmd,
                execute=_make_authorized_executor(cmd, explanation),
                cancel_note=(
                    f"[Sistema - Terminal Linux]: El usuario CANCELÓ la ejecución del comando `{cmd}`. "
                    "Confírmale en 1 oración que no tocaste nada."
                ),
            ),
            card={
                "kind": "terminal_confirm",
                "title": f"⚠️ Requiere tu autorización: {cmd[:46]}",
                "subtitle": f"{safety_reason} Pulsa Autorizar o escribe 'autorizo'.",
                "command": cmd,
            },
        )
        return (
            f"[Sistema - Autorización de Terminal Requerida]:\n"
            f"- Comando preparado (NO ejecutado aún): `{cmd}`\n"
            f"- Qué hace: {explanation}\n"
            f"- Por qué requiere permiso: {safety_reason}\n"
            "Pídele permiso explícito al usuario antes de ejecutarlo: muéstrale el comando entre backticks (`...`) "
            "y dile que puede pulsar **✅ Autorizar** en la tarjeta o responder **\"autorizo\"** o **\"cancelar\"** "
            "en su próximo mensaje (si dice otra cosa, el comando se descarta)."
        )

    res = execute_terminal_command(cmd)
    status_icon = "💻" if res["ok"] else "⚠️"
    confirmation.set_card({
        "kind": "terminal_result",
        "title": f"{status_icon} $ {cmd[:52]}",
        "subtitle": res["output"].splitlines()[0][:120] if res["output"] else "Listo",
        "command": cmd,
    })
    return _result_note(
        "EJECUTADO CON SEGURIDAD", cmd, explanation, res,
        "Responde al usuario con los datos reales obtenidos de la terminal. Si el usuario quiere ver el detalle, "
        "puedes incluir los datos clave de forma clara.",
    )
