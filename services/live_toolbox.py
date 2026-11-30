"""
Herramientas de Cloe durante el modo llamada (Gemini Live).

Reutiliza los mismos módulos que el chat (terminal segura, control del PC, clima/web, memoria,
Spotify/Google) con la misma política de seguridad. La diferencia clave: en una llamada el
modelo podría "decidir" que el usuario autorizó algo. Por eso responder_autorizacion solo
ejecuta una acción si la TRANSCRIPCIÓN de lo que dijo el usuario contiene un sí claro.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from services import confirmation
from services.memory_tools import add_memory_fact, format_memory_for_system, remove_memory_fact
from services.pc_control_tools import get_system_status_summary, handle_pc_control_intent, launch_desktop_app
from services.terminal_tools import handle_terminal_intent
from services.web_weather_tools import fetch_weather_report, fetch_web_search_summary

CALL_STYLE = """
## ESTÁS EN UNA LLAMADA DE VOZ EN TIEMPO REAL
- Hablas con el usuario como en una llamada telefónica con una amiga cercana: natural, cálida, espontánea.
- Responde en español (México), salvo que el usuario te hable en otro idioma.
- Frases cortas y conversacionales (1 a 3 oraciones). Nada de listas, markdown, emojis ni kaomojis: todo se escucha.
- Puedes reír, dudar ("mmm", "a ver…"), reaccionar ("¡no manches!", "¿en serio?") cuando venga al caso.
- Si te interrumpen, detente y escucha; retoma solo si hace falta.
- Si piden código, explica la idea en voz y di que se lo puedes escribir en el chat cuando cuelguen.
- No digas que eres una "gatita virtual" ni "mascota virtual"; eres Cloe.

## HERRAMIENTAS DURANTE LA LLAMADA
- Úsalas solo cuando el usuario lo pida. Antes de una que tarde, di algo breve ("déjame ver…").
- Para comandos de Linux usa usar_terminal con el comando exacto en "comando". Si la herramienta dice que
  requiere autorización, explícale en voz qué vas a hacer y pregúntale si lo autoriza.
- Llama a responder_autorizacion SOLO después de que el usuario diga claramente "sí, autorizo" o "cancela".
  Nunca la llames por iniciativa propia.
- Nunca inventes resultados: si una herramienta falla, dilo con naturalidad.
""".strip()


def build_call_system_instruction(base_system: str) -> str:
    parts = [base_system.strip()] if base_system else []
    parts.append(CALL_STYLE)
    parts.append(f"Fecha y hora actual: {datetime.now().strftime('%Y-%m-%d %H:%M (%A)')}.")
    mem = format_memory_for_system()
    if mem:
        parts.append(mem)
    return "\n\n".join(parts)


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


_BUILTIN_DECLARATIONS: list[dict] = [
    {
        "name": "usar_terminal",
        "description": (
            "Ejecuta un comando de terminal Linux del usuario con filtro de seguridad. Los comandos de solo "
            "lectura se ejecutan al momento; borrar, mover, sudo, instalar, etc. requieren autorización del usuario."
        ),
        "parameters_json_schema": _obj({
            "peticion": {"type": "string", "description": "Qué pidió el usuario, en sus palabras"},
            "comando": {"type": "string", "description": "Comando bash exacto (no interactivo). Para borrar usa gio trash."},
        }, ["peticion"]),
    },
    {
        "name": "responder_autorizacion",
        "description": (
            "Autoriza o cancela la acción pendiente (comando de terminal, correo o llamada) SOLO cuando el usuario "
            "acaba de decir claramente que sí la autoriza o que la cancela."
        ),
        "parameters_json_schema": _obj({
            "autorizar": {"type": "boolean", "description": "true si el usuario autorizó, false si canceló"},
        }, ["autorizar"]),
    },
    {
        "name": "controlar_pc",
        "description": "Controla el PC: volumen ('sube el volumen a 60', 'silencia el pc') o abrir aplicaciones.",
        "parameters_json_schema": _obj({
            "accion": {"type": "string", "enum": ["volumen", "abrir_app", "estado_sistema"]},
            "detalle": {"type": "string", "description": "Orden de volumen en español o nombre de la app"},
        }, ["accion"]),
    },
    {
        "name": "clima",
        "description": "Clima actual y pronóstico. Sin ciudad usa la ubicación aproximada del usuario.",
        "parameters_json_schema": _obj({"ciudad": {"type": "string"}}),
    },
    {
        "name": "buscar_web",
        "description": "Busca en internet información actual o noticias.",
        "parameters_json_schema": _obj({
            "consulta": {"type": "string"},
            "noticias": {"type": "boolean", "description": "true si busca noticias recientes"},
        }, ["consulta"]),
    },
    {
        "name": "memoria",
        "description": "Guarda u olvida un dato personal del usuario cuando lo pide ('recuerda que…', 'olvida…').",
        "parameters_json_schema": _obj({
            "accion": {"type": "string", "enum": ["guardar", "olvidar"]},
            "dato": {"type": "string"},
        }, ["accion", "dato"]),
    },
]

# Palabras que, dichas por el usuario, cuentan como autorización/cancelación aunque la frase sea larga
_SPOKEN_YES_RE = re.compile(r"\b(?:autor[ií]z\w*|confirm[oa]|adelante|h[aá]zlo|dale|proced[ea]|ejec[uú]tal[oa]|env[ií]al[oa])\b", re.I)
_SPOKEN_NO_RE = re.compile(r"\b(?:canc[eé]l\w*|no\s+lo\s+hagas|mejor\s+no|det[eé]nte|olv[ií]dalo|no\s+autor[ií]z\w*)\b", re.I)


def spoken_decision(text: str) -> str | None:
    """Interpreta lo que dijo el usuario en voz: 'yes', 'no' o None si no es claro."""
    t = (text or "").strip()
    if not t:
        return None
    exact = confirmation.parse_confirmation_reply(t)
    if exact:
        return exact
    if _SPOKEN_NO_RE.search(t):
        return "no"
    if _SPOKEN_YES_RE.search(t):
        return "yes"
    return None


class CloeLiveToolbox:
    def __init__(self, dispatcher: Any = None, tool_definitions: list[dict] | None = None):
        self.dispatcher = dispatcher
        self.extra_defs = tool_definitions or []

    def declarations(self) -> list[dict]:
        decls = [dict(d) for d in _BUILTIN_DECLARATIONS]
        for t in self.extra_defs:
            fn = t.get("function", {})
            if fn.get("name"):
                decls.append({
                    "name": fn["name"],
                    "description": fn.get("description", ""),
                    "parameters_json_schema": fn.get("parameters") or _obj({}),
                })
        return decls

    def execute(self, name: str, args: dict, context: dict) -> dict:
        args = args or {}
        if name == "usar_terminal":
            note = handle_terminal_intent(
                str(args.get("peticion", "")), command=str(args.get("comando", "") or "") or None
            )
            if note is None:
                return {"resultado": "No supe qué comando ejecutar. Pídele al usuario más detalle o indica el comando exacto."}
            return {"resultado": note}

        if name == "responder_autorizacion":
            return self._authorize(bool(args.get("autorizar")), context)

        if name == "controlar_pc":
            accion = str(args.get("accion", ""))
            detalle = str(args.get("detalle", "") or "")
            if accion == "estado_sistema":
                return {"resultado": get_system_status_summary()}
            if accion == "abrir_app":
                return {"resultado": launch_desktop_app(detalle)}
            note = handle_pc_control_intent(detalle or "¿en cuánto está el volumen?")
            return {"resultado": note or "No reconocí la orden de volumen."}

        if name == "clima":
            return {"resultado": fetch_weather_report(str(args.get("ciudad", "") or "") or None)}

        if name == "buscar_web":
            return {"resultado": fetch_web_search_summary(str(args.get("consulta", "")), bool(args.get("noticias")))}

        if name == "memoria":
            dato = str(args.get("dato", "")).strip()
            if args.get("accion") == "olvidar":
                return {"resultado": f"Se borraron {remove_memory_fact(dato)} recuerdos sobre '{dato}'."}
            return {"resultado": "Guardado." if add_memory_fact(dato) else "Ya lo sabía (o era muy corto)."}

        if self.dispatcher is not None:
            try:
                return {"resultado": json.loads(self.dispatcher.run(name, args))}
            except json.JSONDecodeError:
                return {"resultado": self.dispatcher.run(name, args)}
        return {"error": f"Herramienta desconocida: {name}"}

    @staticmethod
    def _authorize(wants: bool, context: dict) -> dict:
        pending = confirmation.get_pending()
        if pending is None:
            return {"resultado": "No hay ninguna acción pendiente de autorización (caducó o ya se resolvió). No se ejecutó nada."}

        said = spoken_decision(context.get("last_user_text", "")) or spoken_decision(context.get("previous_user_text", ""))
        if said == "no" or (said is None and not wants):
            return {"resultado": confirmation.resolve_pending("no")}
        if said == "yes" and wants:
            return {"resultado": confirmation.resolve_pending("sí")}
        # El modelo quiere autorizar pero el usuario no lo dijo claramente: no se ejecuta.
        return {
            "resultado": (
                "No ejecuté nada: no escuché al usuario autorizar claramente. "
                "Pídele que diga en voz alta 'sí, autorizo' o 'cancela'."
            ),
            "pendiente": pending.summary,
        }
