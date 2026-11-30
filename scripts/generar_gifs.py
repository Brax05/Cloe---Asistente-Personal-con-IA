#!/usr/bin/env python3
"""
Genera los GIFs de demostración de docs/ renderizando la GUI REAL de Cloe fuera de pantalla.

Las conversaciones están guionizadas (no se llama a ningún LLM, micrófono ni servicio externo):
sirven para mostrar la interfaz y los flujos. Los componentes que se ven (burbuja, tarjetas de
autorización, estados del orbe, modo llamada) son los de gui/desktop_pet.py, sin modificar.

Uso:
    pip install -r requirements-dev.txt
    QT_QPA_PLATFORM=offscreen python scripts/generar_gifs.py
"""

from __future__ import annotations

import os
import sys
import time
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT_DIR = os.path.join(ROOT, "docs", "gifs")

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from PyQt6.QtCore import QBuffer, QCoreApplication, QEvent, QIODevice  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("desktop_pet", os.path.join(ROOT, "gui", "desktop_pet.py"))
dp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dp)

from services import confirmation  # noqa: E402
from services import terminal_tools  # noqa: E402
from tools import ToolDispatcher  # noqa: E402

FRAME_MS = 70
PAD = 26
CAPTION_H = 54


# ── Entorno de demostración: sin red, sin micro, sin LLM ──────────────────────

def _offline_backend(self):
    self.services = {}
    self.tools = []
    self.messages = [{"role": "system", "content": "demo"}]
    self.client = object()
    self.dispatcher = ToolDispatcher({})


class _NoCards:
    """Sustituye a ContextMediaFetcher (que busca carátulas en internet)."""

    def __init__(self, *_a, **_k):
        self.cards_ready = types.SimpleNamespace(connect=lambda *_: None)

    def start(self):
        pass


dp.CloePet._connect_backend = _offline_backend
dp.CloePet._schedule_solo = lambda self: None
dp.CloePet._schedule_random_cat = lambda self, first_run=False: None
dp.CloePet._init_voice_async = lambda self, then_listen=False: None
dp.CloePet._enforce_always_on_top = lambda self: None
dp.ContextMediaFetcher = _NoCards
# El nombre de usuario real no aparece en los GIFs
terminal_tools.HOME_DIR = "/home/usuario"


# ── Captura de cuadros ────────────────────────────────────────────────────────

class Recorder:
    def __init__(self, app: QApplication, pet, title: str, subtitle: str):
        self.app, self.pet = app, pet
        self.title, self.subtitle = title, subtitle
        self.shots: list[Image.Image] = []
        self._font_t = _font(19, bold=True)
        self._font_s = _font(13)
        self._bg = None

    def _background(self, w: int, h: int) -> Image.Image:
        if self._bg is None or self._bg.size != (w, h):
            bg = Image.new("RGB", (w, h), (14, 16, 26))
            px = ImageDraw.Draw(bg)
            for y in range(h):  # degradado tipo escritorio oscuro
                t = y / max(1, h - 1)
                px.line([(0, y), (w, y)], fill=(int(16 + 18 * t), int(18 + 10 * t), int(32 + 26 * t)))
            d = ImageDraw.Draw(bg)
            d.text((PAD, 14), self.title, font=self._font_t, fill=(125, 207, 255))
            d.text((PAD, 37), self.subtitle, font=self._font_s, fill=(154, 165, 206))
            self._bg = bg
        return self._bg.copy()

    def snap(self, count: int = 1) -> None:
        self.app.processEvents()
        # processEvents() no ejecuta los deleteLater(): sin esto, tarjetas viejas se verían superpuestas
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        self.app.processEvents()
        img = self.pet.grab().toImage()
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        shot = Image.open(__import__("io").BytesIO(bytes(buf.data()))).convert("RGBA")
        for _ in range(count):
            self.shots.append(shot)

    def wait(self, ms: int) -> None:
        """Deja correr las animaciones reales de la GUI y graba un cuadro cada FRAME_MS."""
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            step_end = time.monotonic() + FRAME_MS / 1000
            while time.monotonic() < step_end:
                self.app.processEvents()
                time.sleep(0.005)
            self.snap()

    def save(self, name: str) -> str:
        os.makedirs(OUT_DIR, exist_ok=True)
        path = os.path.join(OUT_DIR, name)
        # La ventana alinea todo abajo: recorta el espacio vacío común a todos los cuadros
        top = min((sh.getbbox() or (0, 0, 0, sh.height))[1] for sh in self.shots)
        top = max(0, top - 8)
        composed = []
        for sh in self.shots:
            sh = sh.crop((0, top, sh.width, sh.height))
            canvas = self._background(sh.width + PAD * 2, sh.height + PAD + CAPTION_H)
            canvas.paste(sh, (PAD, CAPTION_H), sh)
            composed.append(canvas)
        # Fusiona cuadros idénticos consecutivos para que el GIF pese menos
        frames, durations = [], []
        for f in composed:
            if frames and f.tobytes() == frames[-1].tobytes():
                durations[-1] += FRAME_MS
            else:
                frames.append(f)
                durations.append(FRAME_MS)
        durations[-1] += 1800  # pausa al final antes de repetir
        pal = [f.convert("P", palette=Image.Palette.ADAPTIVE, colors=128) for f in frames]
        pal[0].save(path, save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True, disposal=1)
        return path


def _font(size: int, bold: bool = False):
    for cand in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf" if bold else "/usr/share/fonts/truetype/ubuntu/Ubuntu-R.ttf",
    ):
        if os.path.exists(cand):
            return ImageFont.truetype(cand, size)
    return ImageFont.load_default()


# ── Acciones guionizadas sobre la GUI real ────────────────────────────────────

def type_and_send(rec: Recorder, text: str) -> None:
    field = rec.pet._popup_panel._field
    field.setFocus()
    for i in range(1, len(text) + 1):
        field.setText(text[:i])
        if i % 2 == 0 or i == len(text):
            rec.snap()
    rec.wait(350)
    field.clear()
    rec.pet._append_message("Tú", text)
    rec.pet._last_user_input = text
    rec.pet._streaming_buffer = ""
    rec.pet._set_state_mode("thinking")
    rec.pet._popup_panel.set_generating(True)
    rec.pet._popup_panel.set_cards([])
    rec.pet._popup_panel.update_single_exchange(text, "…", streaming=True)
    rec.wait(700)


def stream_reply(rec: Recorder, reply: str, tok_s: float = 38.0) -> None:
    words = reply.split(" ")
    for i, w in enumerate(words):
        rec.pet._on_stream_token(w + (" " if i < len(words) - 1 else ""))
        if i % 2 == 1:
            rec.snap()
    rec.pet._on_response_text_done(reply, tok_s, len(words))
    rec.pet._on_turn_completed()
    rec.wait(300)


def scene_chat(app) -> str:
    pet = dp.CloePet()
    pet.show()
    rec = Recorder(app, pet, "Cloe — asistente de escritorio", "Burbuja de chat, respuestas en streaming y estados del orbe")
    rec.wait(600)
    pet._popup_panel.set_bubble_visible(True)
    pet._popup_panel.update_single_exchange(None, "**ฅ^•ﻌ•^ฅ ¡Hola!** Soy Cloe. ¿En qué te ayudo hoy?")
    rec.wait(900)
    type_and_send(rec, "¿Cómo está mi PC?")
    stream_reply(
        rec,
        "¡Va bien! 💻 Tienes la **RAM al 46 %**, el disco con **212 GB libres** y la CPU tranquila (~12 %). "
        "La batería está al **84 %** y cargando ⚡. ¿Quieres que cierre algo pesado?",
    )
    rec.wait(1200)
    type_and_send(rec, "Recuerda que mi proyecto se llama Cloe")
    stream_reply(rec, "¡Anotado! 📝 Lo guardé en mi memoria: tu proyecto se llama **Cloe**. Me acordaré la próxima vez (=^･ω･^=)")
    rec.wait(900)
    pet._popup_panel._toggle_settings()
    rec.wait(1600)
    pet._popup_panel._toggle_settings()
    rec.wait(500)
    path = rec.save("cloe_chat.gif")
    pet.close()
    return path


def scene_terminal(app) -> str:
    pet = dp.CloePet()
    pet.show()
    rec = Recorder(app, pet, "Terminal segura", "Lo delicado espera tu autorización · borrar envía a la papelera")
    pet._popup_panel.set_bubble_visible(True)
    pet._popup_panel.update_single_exchange(None, "Puedo usar la terminal por ti, con cuidado 🛡️")
    rec.wait(700)

    # 1) Consulta segura: se ejecuta al momento
    type_and_send(rec, "¿Cuál es mi IP?")
    confirmation.set_card({
        "kind": "terminal_result", "title": "💻 $ ip -brief addr show",
        "subtitle": "wlp0s20f3  UP  192.168.1.42/24", "command": "ip -brief addr show",
    })
    stream_reply(rec, "Tu IP local es **192.168.1.42** (Wi-Fi `wlp0s20f3`). Es un comando de solo lectura, así que lo ejecuté directo.")
    rec.wait(1300)

    # 2) Borrado: requiere autorización (flujo real del clasificador de seguridad)
    type_and_send(rec, "Borra la carpeta pruebas_viejas del escritorio")
    original_exec = terminal_tools.execute_terminal_command
    terminal_tools.execute_terminal_command = lambda cmd, timeout=12: {
        "ok": True, "returncode": 0, "output": "(Comando ejecutado correctamente sin salida en texto)", "cwd": "/home/usuario",
    }
    try:
        terminal_tools.process_planned_command(
            "gio trash -- /home/usuario/Escritorio/pruebas_viejas", "Enviar a la papelera /home/usuario/Escritorio/pruebas_viejas"
        )
        stream_reply(
            rec,
            "Encontré `pruebas_viejas` en tu Escritorio. Borrar necesita tu permiso: la enviaré a la **papelera** "
            "(se puede recuperar). ¿La autorizo? Pulsa **✅ Autorizar** o dime *autorizo*.",
        )
        rec.wait(1500)
        # Clic en "Autorizar"
        note = confirmation.resolve_pending("autorizo el comando")
        assert note and "AUTORIZADO" in note
        pet._append_message("Tú", "autorizo el comando")
        pet._last_user_input = "autorizo el comando"
        pet._popup_panel.update_single_exchange("autorizo el comando", "…", streaming=True)
        pet._set_state_mode("thinking")
        rec.wait(600)
        stream_reply(rec, "¡Listo! ✅ `pruebas_viejas` está en la papelera. Si te arrepientes, la recuperas desde ahí.")
        rec.wait(1300)
    finally:
        terminal_tools.execute_terminal_command = original_exec

    # 3) Comando destructivo: bloqueado siempre
    type_and_send(rec, "terminal: rm -rf ~")
    terminal_tools.process_planned_command("rm -rf ~", "Ejecutar `rm -rf ~`")
    stream_reply(rec, "Eso no lo puedo hacer 🛡️ Borraría **toda tu carpeta personal**. Mi protocolo lo bloquea siempre, aunque lo autorices.")
    rec.wait(1600)
    path = rec.save("cloe_terminal_segura.gif")
    pet.close()
    return path


def scene_call(app) -> str:
    pet = dp.CloePet()
    pet.show()
    rec = Recorder(app, pet, "Modo llamada (Gemini Live)", "Voz a voz en tiempo real · la puedes interrumpir como a una persona")
    rec.wait(500)
    ev = pet._on_call_event

    pet._dock.set_call_active(True)
    pet._show_call_message("📞 **Llamando a Cloe…** habla cuando quieras. Pulsa 📞 para colgar.")
    ev("state", {"state": "connecting"})
    rec.wait(800)
    ev("info", {"message": "Cancelación de eco activa: puedes interrumpir a Cloe cuando quieras."})
    ev("state", {"state": "listening"})

    def cloe_says(text: str, cut_at: int | None = None):
        ev("state", {"state": "speaking"})
        words = text.split(" ")
        upto = len(words) if cut_at is None else cut_at
        for i in range(1, upto + 1):
            ev("cloe_text", {"text": " ".join(words[:i]), "final": False})
            rec.wait(150)
        ev("cloe_text", {"text": " ".join(words[:upto]), "final": True})
        if cut_at is None:
            ev("state", {"state": "listening"})

    def user_says(text: str):
        words = text.split(" ")
        for i in range(1, len(words) + 1):
            ev("level", {"value": 0.25 + 0.5 * ((i * 37) % 10) / 10})
            ev("user_text", {"text": " ".join(words[:i]), "final": False})
            rec.wait(170)
        ev("level", {"value": 0.05})
        ev("user_text", {"text": text, "final": True})
        rec.wait(250)  # < 1 s de respuesta

    cloe_says("¡Holaaa! Qué gusto escucharte. ¿Cómo va tu noche?")
    rec.wait(500)
    user_says("Bien, oye, ¿qué clima va a hacer mañana?")
    cloe_says("Mañana amanece fresco, unos doce grados, y por la tarde sube a veintitrés con cielo despejado, perfecto para", cut_at=16)
    # Interrupción (barge-in): el usuario habla encima y Cloe se calla al instante
    ev("state", {"state": "listening"})
    user_says("¡Espera! ¿Y va a llover?")
    cloe_says("Jaja, no, tranqui: cero lluvia. Puedes dejar el paraguas en casa.")
    rec.wait(700)
    user_says("Perfecto, gracias Cloe")
    cloe_says("¡De nada! Aquí estoy cuando quieras. ¡Bye!")
    rec.wait(600)
    ev("state", {"state": "ended"})
    rec.wait(1400)
    path = rec.save("cloe_modo_llamada.gif")
    pet.close()
    return path


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    for fn in (scene_chat, scene_terminal, scene_call):
        path = fn(app)
        print(f"✓ {os.path.relpath(path, ROOT)}  ({os.path.getsize(path) / 1024:.0f} KB)")
        confirmation.clear_pending()
        confirmation.pop_last_card()


if __name__ == "__main__":
    main()
