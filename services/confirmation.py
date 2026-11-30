"""
Autorización explícita del usuario para acciones delicadas (comandos de terminal, envío de correos...).

Solo existe UNA acción pendiente a la vez. Se autoriza con una respuesta corta y explícita
("autorizo", "sí", "hazlo"...) en el turno siguiente; cualquier otro mensaje del usuario la descarta,
y además caduca a los pocos minutos. Así nunca se ejecuta algo viejo por accidente.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable

PENDING_TTL_S = 180.0

# Textos que envían los botones ✅ Autorizar / ❌ Cancelar de la GUI
_BUTTON_REPLIES = {"autorizo el comando", "cancelar comando"}

# Respuestas cortas que autorizan. Se evalúan sobre el mensaje COMPLETO, no como subcadena.
_YES_RE = re.compile(
    r"^(?:s[ií]|sip|claro|ok(?:ay)?|vale|dale|adelante|hazlo|procede|de\s+acuerdo|por\s+supuesto|"
    r"autoriz[oa]|autorizar|autorizado|autor[ií]zal[oa]|confirm[oa]|confirmar|confirmado|ejec[uú]talo|"
    r"env[ií]alo|m[aá]ndalo|b[oó]rral[oa]s?|elim[ií]nal[oa]s?)"
    r"(?:[\s,]+(?:s[ií]|claro|por\s+favor|porfa|(?:el\s+)?comando|la\s+acci[oó]n|el\s+correo|la\s+llamada|"
    r"hazlo|adelante|dale|cloe|ya|entonces|autorizo|lo\s+autorizo))*$",
    re.IGNORECASE,
)

_NO_RE = re.compile(
    r"^(?:no|nop|nel|cancela(?:r)?|cancelado|cancela\s+eso|no\s+lo\s+hagas|mejor\s+no|det[eé]nte|"
    r"abortar?|alto|rechaz[oa]r?|olv[ií]dalo|d[eé]jalo)"
    r"(?:[\s,]+(?:no|gracias|(?:el\s+)?comando|la\s+acci[oó]n|el\s+correo|la\s+llamada|cloe|mejor|por\s+favor|todav[ií]a|a[uú]n))*$",
    re.IGNORECASE,
)


def parse_confirmation_reply(user_text: str) -> str | None:
    """Devuelve 'yes', 'no' o None si el texto no es una respuesta corta de autorización."""
    cleaned = re.sub(r"[¡!¿?.\s]+$", "", (user_text or "").strip())
    cleaned = re.sub(r"^[¡¿\s]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned or len(cleaned) > 60:
        return None
    if _NO_RE.match(cleaned):
        return "no"
    if _YES_RE.match(cleaned):
        return "yes"
    return None


@dataclass
class PendingAction:
    kind: str                      # "terminal" | "email" | ...
    summary: str                   # texto corto para mostrar (comando, destinatario...)
    execute: Callable[[], str]     # ejecuta la acción y devuelve la nota de sistema para el LLM
    cancel_note: str               # nota de sistema si el usuario cancela
    created_at: float = field(default_factory=time.monotonic)

    def expired(self) -> bool:
        return (time.monotonic() - self.created_at) > PENDING_TTL_S


_PENDING: PendingAction | None = None
_LAST_CARD: dict | None = None


def set_pending(action: PendingAction, card: dict | None = None) -> None:
    """Registra la acción pendiente (reemplaza cualquier otra anterior)."""
    global _PENDING
    _PENDING = action
    if card is not None:
        set_card(card)


def get_pending() -> PendingAction | None:
    global _PENDING
    if _PENDING is not None and _PENDING.expired():
        _PENDING = None
    return _PENDING


def clear_pending() -> None:
    global _PENDING
    _PENDING = None


def set_card(card: dict | None) -> None:
    global _LAST_CARD
    _LAST_CARD = card


def pop_last_card() -> dict | None:
    """Extrae y limpia la última tarjeta visual (terminal / autorización) para la GUI."""
    global _LAST_CARD
    card = _LAST_CARD
    _LAST_CARD = None
    return card


def resolve_pending(user_text: str) -> str | None:
    """
    Si hay una acción pendiente, interpreta la respuesta del usuario:
      - autoriza  -> ejecuta y devuelve la nota de resultado
      - cancela   -> devuelve la nota de cancelación
      - otra cosa -> descarta la acción en silencio (no se ejecuta nunca) y devuelve None
    Sin acción pendiente devuelve None.
    """
    pending = get_pending()
    if pending is None:
        if (user_text or "").strip().lower() in _BUTTON_REPLIES:
            # Botón de una tarjeta vieja: la acción ya caducó o se descartó. Que el LLM no finja ejecutarla.
            return (
                "[Sistema: No hay ninguna acción pendiente de autorización (caducó o se descartó). "
                "No se ejecutó nada. Díselo al usuario en 1 oración y que lo vuelva a pedir si aún lo quiere.]"
            )
        return None
    reply = parse_confirmation_reply(user_text)
    clear_pending()
    if reply == "yes":
        return pending.execute()
    if reply == "no":
        set_card({
            "kind": "terminal_result",
            "title": "🛑 Acción cancelada",
            "subtitle": f"No se ejecutó: {pending.summary[:120]}",
            "command": pending.summary,
        })
        return pending.cancel_note
    return None
