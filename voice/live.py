"""
Modo llamada de Cloe: conversación de voz en tiempo real con Gemini Live (voz a voz).

A diferencia del modo de voz clásico (grabar → Whisper → LLM → TTS), aquí el modelo escucha
el audio directamente y responde con audio en streaming:
  - responde en menos de un segundo,
  - puedes interrumpirla mientras habla (barge-in),
  - detecta solo cuándo terminaste de hablar,
  - entona de forma natural.

Piezas:
  EchoCanceller  → cancelación de eco WebRTC de PipeWire, solo mientras dura la llamada
  MicStream      → micrófono PCM 16 kHz en streaming (pw-record / arecord)
  SpeakerStream  → altavoz PCM 24 kHz en streaming (pw-play / aplay), vaciable al instante
  LiveCallSession→ sesión con Gemini Live en un hilo propio (asyncio), con reconexión y herramientas

Escrito desde cero con la documentación oficial de la Live API y el SDK google-genai (Apache-2.0).
"""

from __future__ import annotations

import array
import asyncio
import math
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

MIC_RATE = 16000
SPEAKER_RATE = 24000
CHUNK_MS = 40
MIC_CHUNK_BYTES = MIC_RATE * 2 * CHUNK_MS // 1000  # 1280 bytes = 40 ms mono s16

DEFAULT_MODEL = "gemini-3.8-live"
DEFAULT_FALLBACK_MODELS = ("gemini-2.5-flash-native-audio-preview-12-2025",)


class LiveError(RuntimeError):
    pass


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name, default) or default).strip()


@dataclass
class LiveConfig:
    api_key: str = ""
    model: str = DEFAULT_MODEL
    fallback_models: tuple[str, ...] = DEFAULT_FALLBACK_MODELS
    voice_name: str = "Kore"
    # auto: intenta cancelar eco; si no se puede, silencia el micro mientras Cloe habla.
    # on: exige cancelación de eco. off: micro abierto siempre (úsalo con audífonos).
    echo_cancel: str = "auto"
    silence_ms: int = 0              # 0 = valor por defecto del servidor
    max_minutes: float = 30.0        # fusible: la llamada se corta sola tras este tiempo
    mic_target: str = ""
    speaker_target: str = ""

    @classmethod
    def from_env(cls) -> "LiveConfig":
        fallbacks = _env("CLOE_LIVE_FALLBACK_MODELS", ",".join(DEFAULT_FALLBACK_MODELS))
        try:
            silence = int(_env("CLOE_LIVE_SILENCE_MS", "0") or 0)
        except ValueError:
            silence = 0
        try:
            max_minutes = float(_env("CLOE_LIVE_MAX_MINUTES", "30") or 30)
        except ValueError:
            max_minutes = 30.0
        return cls(
            api_key=_env("GEMINI_API_KEY"),
            model=_env("CLOE_LIVE_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL,
            fallback_models=tuple(m.strip() for m in fallbacks.split(",") if m.strip()),
            voice_name=_env("CLOE_LIVE_VOICE", "Kore") or "Kore",
            echo_cancel=(_env("CLOE_LIVE_ECHO_CANCEL", "auto") or "auto").lower(),
            silence_ms=max(0, silence),
            max_minutes=max(1.0, max_minutes),
            mic_target=_env("CLOE_MIC_TARGET"),
            speaker_target=_env("CLOE_SPEAKER_TARGET"),
        )


def pcm_level(data: bytes) -> float:
    """Nivel RMS normalizado 0..1 de un bloque PCM s16 (para animar el orbe)."""
    if len(data) < 2:
        return 0.0
    samples = array.array("h")
    samples.frombytes(data[: len(data) - (len(data) % 2)])
    if not samples:
        return 0.0
    acc = 0
    for s in samples[::4]:  # submuestreo: suficiente para un vúmetro
        acc += s * s
    rms = math.sqrt(acc / max(1, len(samples[::4]))) / 32768.0
    return min(1.0, rms * 4.0)


# ── Cancelación de eco (PipeWire, temporal) ───────────────────────────────────

class EchoCanceller:
    """
    Lanza una instancia propia de PipeWire con el módulo echo-cancel (WebRTC) durante la llamada.
    Usa como referencia el monitor de la salida predeterminada, así el micro "no oye" a Cloe.
    No cambia los dispositivos predeterminados del usuario y desaparece al terminar.
    """

    SOURCE = "cloe_aec_source"

    def __init__(self, mic_target: str = ""):
        self.mic_target = mic_target
        self._proc: subprocess.Popen | None = None
        self._conf_path: str | None = None

    @staticmethod
    def available() -> bool:
        return bool(shutil.which("pipewire") and shutil.which("pw-dump"))

    def build_conf(self) -> str:
        target = f' target.object = "{self.mic_target}"' if self.mic_target else ""
        return (
            "context.properties = { log.level = 1 }\n"
            "context.spa-libs = { audio.convert.* = audioconvert/libspa-audioconvert "
            "support.* = support/libspa-support }\n"
            "context.modules = [\n"
            "  { name = libpipewire-module-rt flags = [ ifexists nofail ] }\n"
            "  { name = libpipewire-module-protocol-native }\n"
            "  { name = libpipewire-module-client-node }\n"
            "  { name = libpipewire-module-adapter }\n"
            "  { name = libpipewire-module-echo-cancel\n"
            "    args = {\n"
            "      library.name = aec/libspa-aec-webrtc\n"
            "      monitor.mode = true\n"
            f"      capture.props = {{ node.name = \"cloe_aec_capture\" node.passive = true{target} }}\n"
            f"      source.props = {{ node.name = \"{self.SOURCE}\" node.description = \"Cloe (sin eco)\" "
            "priority.session = 1 priority.driver = 1 }\n"
            "      sink.props = { node.name = \"cloe_aec_sink\" node.passive = true "
            "priority.session = 1 priority.driver = 1 }\n"
            "    }\n"
            "  }\n"
            "]\n"
        )

    @classmethod
    def _source_exists(cls) -> bool:
        try:
            out = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=3).stdout
        except Exception:
            return False
        return f'"node.name": "{cls.SOURCE}"' in out

    def start(self, timeout_s: float = 4.0) -> bool:
        if not self.available():
            return False
        fd, path = tempfile.mkstemp(prefix="cloe-aec-", suffix=".conf")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(self.build_conf())
        self._conf_path = path
        try:
            self._proc = subprocess.Popen(
                ["pipewire", "-c", path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            self.stop()
            return False
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                break
            if self._source_exists():
                return True
            time.sleep(0.2)
        self.stop()
        return False

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        if self._conf_path:
            try:
                os.remove(self._conf_path)
            except OSError:
                pass
            self._conf_path = None


# ── Micrófono y altavoz en streaming ──────────────────────────────────────────

def _kill(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=1)
    except subprocess.TimeoutExpired:
        proc.kill()


def mic_command(target: str = "", rate: int = MIC_RATE) -> list[str]:
    if shutil.which("pw-record"):
        cmd = ["pw-record", "--rate", str(rate), "--channels", "1", "--format", "s16", "--latency", "20ms"]
        if target:
            cmd += ["--target", target]
        return cmd + ["-a", "-"]
    if shutil.which("arecord"):
        cmd = ["arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(rate), "-c", "1"]
        if target:
            cmd += ["-D", target]
        return cmd + ["-"]
    raise LiveError("No encontré pw-record ni arecord para el micrófono.")


def speaker_command(target: str = "", rate: int = SPEAKER_RATE) -> list[str]:
    if shutil.which("pw-play"):
        cmd = ["pw-play", "--rate", str(rate), "--channels", "1", "--format", "s16", "--latency", "40ms"]
        if target:
            cmd += ["--target", target]
        return cmd + ["-a", "-"]
    if shutil.which("aplay"):
        cmd = ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(rate), "-c", "1"]
        if target:
            cmd += ["-D", target]
        return cmd + ["-"]
    raise LiveError("No encontré pw-play ni aplay para el altavoz.")


class MicStream:
    def __init__(self, target: str = ""):
        self.target = target
        self._proc: subprocess.Popen | None = None

    def start(self) -> None:
        self._proc = subprocess.Popen(
            mic_command(self.target), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0
        )

    def read(self) -> bytes:
        """Bloquea hasta tener ~40 ms de audio. b'' si el micrófono se cerró."""
        proc = self._proc
        if proc is None or proc.stdout is None:
            return b""
        return proc.stdout.read(MIC_CHUNK_BYTES) or b""

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        _kill(proc)


class SpeakerStream:
    """Reproduce PCM 24 kHz en cuanto llega. flush() corta en seco (para interrupciones)."""

    def __init__(self, target: str = ""):
        self.target = target
        self._proc: subprocess.Popen | None = None
        self._queue: "queue.Queue[bytes | None]" = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._busy_until = 0.0
        self._generation = 0

    def _spawn(self) -> None:
        self._proc = subprocess.Popen(
            speaker_command(self.target), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, bufsize=0,
        )

    def start(self) -> None:
        with self._lock:
            self._spawn()
        self._thread = threading.Thread(target=self._writer, name="cloe-live-speaker", daemon=True)
        self._thread.start()

    def _writer(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            with self._lock:
                proc = self._proc
            if proc is None or proc.stdin is None:
                continue
            try:
                proc.stdin.write(item)
            except (BrokenPipeError, OSError, ValueError):
                with self._lock:
                    if self._proc is proc:
                        try:
                            self._spawn()
                        except Exception:
                            self._proc = None

    def write(self, data: bytes) -> None:
        if not data:
            return
        now = time.monotonic()
        self._busy_until = max(self._busy_until, now) + len(data) / (SPEAKER_RATE * 2)
        self._queue.put(data)

    def is_active(self, tail_s: float = 0.25) -> bool:
        """¿Está sonando Cloe (o acaba de terminar hace menos de tail_s)?"""
        return time.monotonic() < self._busy_until + tail_s

    def flush(self) -> None:
        """Descarta todo lo pendiente y lo que está en el búfer del reproductor."""
        try:
            while True:
                self._queue.get_nowait()
        except queue.Empty:
            pass
        self._busy_until = 0.0
        with self._lock:
            old = self._proc
            try:
                self._spawn()
            except Exception:
                self._proc = None
        _kill(old)

    def stop(self) -> None:
        self._queue.put(None)
        with self._lock:
            proc, self._proc = self._proc, None
        _kill(proc)


# ── Herramientas ──────────────────────────────────────────────────────────────

class LiveToolbox(Protocol):
    def declarations(self) -> list[dict]: ...

    def execute(self, name: str, args: dict, context: dict) -> dict: ...


# ── Sesión de llamada ─────────────────────────────────────────────────────────

EventCallback = Callable[[str, dict], None]


def _is_setup_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(k in msg for k in (
        "not found", "404", "not supported", "unsupported", "1008", "permission", "invalid",
        "does not exist", "quota", "resource_exhausted", "429", "1007",
    ))


@dataclass
class _TurnState:
    user_buf: str = ""
    cloe_buf: str = ""
    cloe_speaking: bool = False
    last_user_final: str = ""
    user_spoke_at: float = 0.0
    transcripts: list = field(default_factory=list)


class LiveCallSession:
    """
    Llamada en curso con Cloe. Corre en un hilo propio; comunica todo por on_event(tipo, datos):
      state      {"state": "connecting"|"listening"|"speaking"|"ended"}
      user_text  {"text": str, "final": bool}
      cloe_text  {"text": str, "final": bool}
      level      {"value": float}           (nivel del micrófono, ~10 veces por segundo)
      tool       {"name": str, "result": dict}
      info       {"message": str}
      error      {"message": str}
    """

    def __init__(
        self,
        config: LiveConfig,
        system_instruction: str,
        toolbox: LiveToolbox | None = None,
        on_event: EventCallback | None = None,
        greeting: str | None = "Acabo de iniciar una llamada contigo. Salúdame breve y con naturalidad.",
    ):
        self.config = config
        self.system_instruction = system_instruction
        self.toolbox = toolbox
        self.on_event = on_event or (lambda _k, _d: None)
        self.greeting = greeting
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._outbox: asyncio.Queue | None = None
        self._resume_handle: str | None = None
        self._model_in_use = ""
        self._mic = MicStream()
        self._speaker = SpeakerStream(config.speaker_target)
        self._aec = EchoCanceller(config.mic_target)
        self._half_duplex = False
        self._turn = _TurnState()
        self._last_level_emit = 0.0
        self._accepting_audio = False   # solo se manda micro con una conexión abierta (sin audio viejo)

    # API pública ---------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def model(self) -> str:
        return self._model_in_use

    def start(self) -> None:
        if not self.config.api_key:
            raise LiveError(
                "El modo llamada necesita GEMINI_API_KEY (gratis en https://aistudio.google.com/apikey)."
            )
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._thread_main, name="cloe-live-call", daemon=True)
        self._thread.start()

    def stop(self, wait: bool = True) -> None:
        self._stop.set()
        loop = self._loop
        if loop is not None and self._outbox is not None:
            try:
                loop.call_soon_threadsafe(self._outbox.put_nowait, ("stop", None))
            except RuntimeError:
                pass
        if wait and self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)

    def send_text(self, text: str) -> None:
        """Envía texto a la conversación (p.ej. lo que el usuario escribe en la burbuja)."""
        loop = self._loop
        if loop is not None and self._outbox is not None and text.strip():
            loop.call_soon_threadsafe(self._outbox.put_nowait, ("text", text.strip()))

    # Interno -------------------------------------------------------------------
    def _emit(self, kind: str, **data: Any) -> None:
        try:
            self.on_event(kind, data)
        except Exception:
            pass

    def _thread_main(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception as exc:  # pragma: no cover - red de seguridad
            self._emit("error", message=f"La llamada se cortó: {exc}")
        finally:
            self._cleanup_audio()
            self._emit("state", state="ended")

    def _setup_audio(self) -> None:
        mic_target = self.config.mic_target
        mode = self.config.echo_cancel
        self._half_duplex = False
        if mode in ("auto", "on"):
            if self._aec.start():
                mic_target = EchoCanceller.SOURCE
                self._emit("info", message="Cancelación de eco activa: puedes interrumpir a Cloe cuando quieras.")
            elif mode == "on":
                raise LiveError("No pude activar la cancelación de eco de PipeWire (CLOE_LIVE_ECHO_CANCEL=on).")
            else:
                self._half_duplex = True
                self._emit("info", message=(
                    "Sin cancelación de eco: el micrófono se silencia mientras Cloe habla. "
                    "Con audífonos usa CLOE_LIVE_ECHO_CANCEL=off para poder interrumpirla."
                ))
        self._mic = MicStream(mic_target)
        self._mic.start()
        self._speaker.start()

    def _cleanup_audio(self) -> None:
        for part in (self._mic, self._speaker, self._aec):
            try:
                part.stop()
            except Exception:
                pass

    def build_connect_config(self, types: Any) -> Any:
        kwargs: dict[str, Any] = {
            "response_modalities": ["AUDIO"],
            "system_instruction": self.system_instruction,
            "speech_config": types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.config.voice_name)
                )
            ),
            "input_audio_transcription": types.AudioTranscriptionConfig(),
            "output_audio_transcription": types.AudioTranscriptionConfig(),
            "context_window_compression": types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
            "session_resumption": types.SessionResumptionConfig(handle=self._resume_handle),
        }
        if self.config.silence_ms:
            kwargs["realtime_input_config"] = types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    silence_duration_ms=self.config.silence_ms
                )
            )
        if self.toolbox is not None:
            decls = self.toolbox.declarations()
            if decls:
                kwargs["tools"] = [types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in decls])]
        return types.LiveConnectConfig(**kwargs)

    def _mic_reader(self) -> None:
        """Hilo: lee el micrófono y lo pasa al bucle asyncio."""
        silence = bytes(MIC_CHUNK_BYTES)
        while not self._stop.is_set():
            chunk = self._mic.read()
            if not chunk:
                if self._stop.is_set():
                    return
                time.sleep(0.05)
                continue
            now = time.monotonic()
            if now - self._last_level_emit > 0.1:
                self._last_level_emit = now
                self._emit("level", value=pcm_level(chunk))
            if self._half_duplex and self._speaker.is_active():
                chunk = silence  # sin AEC: que Cloe no se escuche a sí misma
            loop, box = self._loop, self._outbox
            if loop is None or box is None or not self._accepting_audio:
                continue
            try:
                loop.call_soon_threadsafe(_put_dropping_oldest, box, ("audio", chunk))
            except RuntimeError:
                return

    async def _main(self) -> None:
        from google import genai
        from google.genai import types

        self._loop = asyncio.get_running_loop()
        self._outbox = asyncio.Queue(maxsize=200)
        self._emit("state", state="connecting")
        self._setup_audio()
        threading.Thread(target=self._mic_reader, name="cloe-live-mic", daemon=True).start()

        client = genai.Client(api_key=self.config.api_key, http_options={"api_version": "v1beta"})
        models = [self.config.model] + [m for m in self.config.fallback_models if m != self.config.model]
        deadline = time.monotonic() + self.config.max_minutes * 60
        model_idx = 0
        ever_connected = False
        reconnects = 0
        greeted = False
        fatal_error: BaseException | None = None

        while not self._stop.is_set() and model_idx < len(models):
            model = models[model_idx]
            got_message = [False]
            try:
                async with client.aio.live.connect(model=model, config=self.build_connect_config(types)) as session:
                    self._model_in_use = model
                    if not ever_connected:
                        self._emit("info", message=f"Conectada con {model}.")
                    ever_connected = True
                    fatal_error = None  # p.ej. el modelo anterior falló pero este conectó
                    _drain_audio(self._outbox)
                    self._accepting_audio = True
                    self._emit("state", state="listening")
                    if self.greeting and not greeted:
                        greeted = True
                        await session.send_realtime_input(text=self.greeting)
                    try:
                        reason = await self._pump(session, types, deadline, got_message)
                    finally:
                        self._accepting_audio = False
                if reason == "go_away" and reconnects < 20:
                    reconnects += 1
                    continue
                if reason == "deadline":
                    self._emit("info", message=f"Llamada terminada: se alcanzó el límite de {self.config.max_minutes:.0f} min.")
                break
            except Exception as exc:  # noqa: BLE001
                if self._stop.is_set():
                    break
                if not got_message[0] and not ever_connected and _is_setup_error(exc):
                    model_idx += 1  # este modelo no está disponible para esta clave: probar el siguiente
                    fatal_error = exc
                    continue
                if ever_connected and self._resume_handle and reconnects < 5:
                    reconnects += 1
                    self._emit("info", message="Se cortó la conexión, reconectando…")
                    await asyncio.sleep(1.0)
                    continue
                fatal_error = exc
                break

        if fatal_error is not None and not self._stop.is_set():
            self._emit("error", message=_friendly_error(fatal_error, models))

    async def _pump(self, session: Any, types: Any, deadline: float, got_message: list) -> str:
        """Envía micrófono/texto y procesa mensajes del servidor hasta que algo termine la conexión."""
        sender = asyncio.create_task(self._sender(session, types))
        receiver = asyncio.create_task(self._receiver(session, types, got_message))
        stopper = asyncio.create_task(self._wait_stop_or_deadline(deadline))
        try:
            done, _ = await asyncio.wait({sender, receiver, stopper}, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                exc = task.exception()
                if exc is not None:
                    raise exc
                return task.result()
            return "closed"
        finally:
            for task in (sender, receiver, stopper):
                task.cancel()

    async def _wait_stop_or_deadline(self, deadline: float) -> str:
        while not self._stop.is_set():
            if time.monotonic() > deadline:
                return "deadline"
            await asyncio.sleep(0.25)
        return "stopped"

    async def _sender(self, session: Any, types: Any) -> str:
        assert self._outbox is not None
        while True:
            kind, payload = await self._outbox.get()
            if kind == "stop":
                return "stopped"
            if kind == "audio":
                await session.send_realtime_input(
                    audio=types.Blob(data=payload, mime_type=f"audio/pcm;rate={MIC_RATE}")
                )
            elif kind == "text":
                await session.send_realtime_input(text=payload)

    async def _receiver(self, session: Any, types: Any, got_message: list) -> str:
        while True:
            async for msg in session.receive():
                got_message[0] = True
                reason = await self.handle_message(session, types, msg)
                if reason:
                    return reason

    async def handle_message(self, session: Any, types: Any, msg: Any) -> str | None:
        """Procesa un mensaje del servidor. Devuelve un motivo de fin de conexión o None."""
        upd = getattr(msg, "session_resumption_update", None)
        if upd is not None and getattr(upd, "resumable", False) and getattr(upd, "new_handle", None):
            self._resume_handle = upd.new_handle

        if getattr(msg, "go_away", None) is not None:
            return "go_away"

        sc = getattr(msg, "server_content", None)
        if sc is not None:
            if getattr(sc, "interrupted", False):
                # El usuario habló encima: callar YA y descartar lo pendiente.
                self._speaker.flush()
                self._finish_cloe_text()
                self._emit("state", state="listening")

            itr = getattr(sc, "input_transcription", None)
            if itr is not None and getattr(itr, "text", None):
                if self._turn.cloe_speaking:
                    self._finish_cloe_text()
                self._turn.user_buf += itr.text
                self._turn.user_spoke_at = time.monotonic()
                self._emit("user_text", text=self._turn.user_buf.strip(), final=False)

            mt = getattr(sc, "model_turn", None)
            if mt is not None:
                for part in getattr(mt, "parts", None) or []:
                    blob = getattr(part, "inline_data", None)
                    data = getattr(blob, "data", None) if blob is not None else None
                    if data:
                        if not self._turn.cloe_speaking:
                            self._finish_user_text()
                            self._turn.cloe_speaking = True
                            self._emit("state", state="speaking")
                        self._speaker.write(data)

            otr = getattr(sc, "output_transcription", None)
            if otr is not None and getattr(otr, "text", None):
                self._turn.cloe_buf += otr.text
                self._emit("cloe_text", text=self._turn.cloe_buf.strip(), final=False)

            if getattr(sc, "turn_complete", False):
                self._finish_cloe_text()
                self._emit("state", state="listening")

        tool_call = getattr(msg, "tool_call", None)
        if tool_call is not None and getattr(tool_call, "function_calls", None):
            self._finish_user_text()
            responses = await asyncio.get_running_loop().run_in_executor(
                None, self._run_tools, list(tool_call.function_calls)
            )
            await session.send_tool_response(
                function_responses=[types.FunctionResponse(**r) for r in responses]
            )
        return None

    def _finish_user_text(self) -> None:
        text = self._turn.user_buf.strip()
        if text:
            self._turn.last_user_final = text
            self._emit("user_text", text=text, final=True)
        self._turn.user_buf = ""

    def _finish_cloe_text(self) -> None:
        text = self._turn.cloe_buf.strip()
        if text:
            self._emit("cloe_text", text=text, final=True)
        self._turn.cloe_buf = ""
        self._turn.cloe_speaking = False

    def tool_context(self) -> dict:
        """Lo último que dijo el usuario (para verificar autorizaciones habladas)."""
        return {
            "last_user_text": (self._turn.user_buf.strip() or self._turn.last_user_final),
            "previous_user_text": self._turn.last_user_final,
        }

    def _run_tools(self, calls: list) -> list[dict]:
        out = []
        for fc in calls:
            name = getattr(fc, "name", "") or ""
            args = dict(getattr(fc, "args", None) or {})
            if self.toolbox is None:
                result = {"error": "No hay herramientas disponibles."}
            else:
                try:
                    result = self.toolbox.execute(name, args, self.tool_context())
                except Exception as exc:  # noqa: BLE001
                    result = {"error": f"Falló la herramienta {name}: {exc}"}
            self._emit("tool", name=name, result=result)
            out.append({"id": getattr(fc, "id", None), "name": name, "response": result})
        return out


def _drain_audio(box: asyncio.Queue | None) -> None:
    if box is None:
        return
    keep = []
    while not box.empty():
        item = box.get_nowait()
        if item[0] != "audio":
            keep.append(item)
    for item in keep:
        box.put_nowait(item)


def _put_dropping_oldest(box: asyncio.Queue, item: tuple) -> None:
    """Si la red va lenta, mejor perder audio viejo que acumular segundos de retraso."""
    if box.full():
        try:
            box.get_nowait()
        except asyncio.QueueEmpty:
            pass
    box.put_nowait(item)


def _friendly_error(exc: BaseException, models: list[str]) -> str:
    msg = str(exc)
    low = msg.lower()
    if "api key" in low or "api_key" in low or "401" in low or "unauthenticated" in low:
        return "La GEMINI_API_KEY no es válida. Revísala en https://aistudio.google.com/apikey"
    if "quota" in low or "429" in low or "resource_exhausted" in low:
        return "Se agotó la cuota gratuita de Gemini Live por ahora. Inténtalo más tarde."
    if _is_setup_error(exc):
        return (
            f"Ninguno de estos modelos de Gemini Live está disponible para tu clave: {', '.join(models)}. "
            "Prueba otro con CLOE_LIVE_MODEL en .env."
        )
    return f"No pude mantener la llamada con Gemini Live: {msg[:240]}"
