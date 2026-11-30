import asyncio
from types import SimpleNamespace as NS

import pytest

from services import confirmation
from services import terminal_tools as tt
from services.live_toolbox import CloeLiveToolbox, build_call_system_instruction, spoken_decision
from voice.live import EchoCanceller, LiveCallSession, LiveConfig, _is_setup_error, pcm_level


class FakeSpeaker:
    def __init__(self):
        self.written = []
        self.flushes = 0

    def write(self, data):
        self.written.append(data)

    def flush(self):
        self.flushes += 1

    def is_active(self, tail_s=0.25):
        return bool(self.written)

    def stop(self):
        pass


class FakeSession:
    def __init__(self):
        self.tool_responses = []

    async def send_tool_response(self, function_responses):
        self.tool_responses.append(function_responses)


class FakeTypes:
    @staticmethod
    def FunctionResponse(**kw):
        return kw


class RecordingToolbox:
    def __init__(self):
        self.calls = []

    def declarations(self):
        return []

    def execute(self, name, args, context):
        self.calls.append((name, args, context))
        return {"resultado": "ok"}


def _session(toolbox=None):
    events = []
    s = LiveCallSession(LiveConfig(api_key="x"), "sys", toolbox=toolbox, on_event=lambda k, d: events.append((k, d)))
    s._speaker = FakeSpeaker()
    return s, events


def _sc(**kw):
    base = dict(interrupted=False, input_transcription=None, model_turn=None, output_transcription=None, turn_complete=False)
    base.update(kw)
    return NS(**base)


def _msg(**kw):
    base = dict(session_resumption_update=None, go_away=None, server_content=None, tool_call=None)
    base.update(kw)
    return NS(**base)


def run(coro):
    return asyncio.run(coro)


def test_audio_and_transcripts_flow():
    s, events = _session()
    fs = FakeSession()
    run(s.handle_message(fs, FakeTypes, _msg(server_content=_sc(input_transcription=NS(text="hola cloe")))))
    audio = NS(parts=[NS(inline_data=NS(data=b"\x01\x02" * 10)), NS(inline_data=NS(data=b"\x03\x04"))])
    run(s.handle_message(fs, FakeTypes, _msg(server_content=_sc(model_turn=audio, output_transcription=NS(text="¡Hola!")))))
    run(s.handle_message(fs, FakeTypes, _msg(server_content=_sc(turn_complete=True))))

    assert s._speaker.written == [b"\x01\x02" * 10, b"\x03\x04"]  # todas las partes, no solo la primera
    assert ("user_text", {"text": "hola cloe", "final": True}) in events
    assert ("cloe_text", {"text": "¡Hola!", "final": True}) in events
    states = [d["state"] for k, d in events if k == "state"]
    assert states == ["speaking", "listening"]


def test_barge_in_flushes_speaker():
    s, events = _session()
    audio = NS(parts=[NS(inline_data=NS(data=b"\x00" * 100))])
    run(s.handle_message(FakeSession(), FakeTypes, _msg(server_content=_sc(model_turn=audio))))
    run(s.handle_message(FakeSession(), FakeTypes, _msg(server_content=_sc(interrupted=True))))
    assert s._speaker.flushes == 1
    assert events[-1] == ("state", {"state": "listening"})


def test_resumption_handle_and_go_away():
    s, _ = _session()
    upd = NS(resumable=True, new_handle="h-123")
    assert run(s.handle_message(FakeSession(), FakeTypes, _msg(session_resumption_update=upd))) is None
    assert s._resume_handle == "h-123"
    assert run(s.handle_message(FakeSession(), FakeTypes, _msg(go_away=NS(time_left="5s")))) == "go_away"


def test_tool_call_gets_user_context_and_response():
    box = RecordingToolbox()
    s, events = _session(box)
    fs = FakeSession()
    run(s.handle_message(fs, FakeTypes, _msg(server_content=_sc(input_transcription=NS(text="sí, autorízalo")))))
    call = NS(function_calls=[NS(id="c1", name="responder_autorizacion", args={"autorizar": True})])
    run(s.handle_message(fs, FakeTypes, _msg(tool_call=call)))
    name, args, ctx = box.calls[0]
    assert name == "responder_autorizacion" and ctx["last_user_text"] == "sí, autorízalo"
    assert fs.tool_responses == [[{"id": "c1", "name": "responder_autorizacion", "response": {"resultado": "ok"}}]]
    assert any(k == "tool" for k, _ in events)


def test_connect_config_builds_with_real_sdk():
    types = pytest.importorskip("google.genai.types")
    s = LiveCallSession(LiveConfig(api_key="x", silence_ms=400), "Eres Cloe", toolbox=CloeLiveToolbox())
    cfg = s.build_connect_config(types)
    assert cfg.response_modalities == ["AUDIO"]
    assert cfg.speech_config.voice_config.prebuilt_voice_config.voice_name == "Kore"
    assert cfg.realtime_input_config.automatic_activity_detection.silence_duration_ms == 400
    names = {d.name for d in cfg.tools[0].function_declarations}
    assert {"usar_terminal", "responder_autorizacion", "clima", "memoria"} <= names


def test_setup_error_detection():
    assert _is_setup_error(Exception("1008 models/gemini-x is not found for API version v1beta"))
    assert _is_setup_error(Exception("429 RESOURCE_EXHAUSTED quota"))
    assert not _is_setup_error(Exception("1006 Abnormal closure"))


def test_pcm_level_bounds():
    assert pcm_level(b"") == 0.0
    assert pcm_level(bytes(1280)) == 0.0
    assert 0.0 < pcm_level(b"\xff\x7f" * 640) <= 1.0


def test_echo_canceller_conf():
    conf = EchoCanceller("alsa_input.mic").build_conf()
    assert EchoCanceller.SOURCE in conf and "libspa-aec-webrtc" in conf
    assert 'target.object = "alsa_input.mic"' in conf


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("CLOE_LIVE_MODEL", "modelo-a")
    monkeypatch.setenv("CLOE_LIVE_FALLBACK_MODELS", "modelo-b, modelo-c")
    monkeypatch.setenv("CLOE_LIVE_ECHO_CANCEL", "OFF")
    cfg = LiveConfig.from_env()
    assert (cfg.api_key, cfg.model, cfg.fallback_models, cfg.echo_cancel) == ("k", "modelo-a", ("modelo-b", "modelo-c"), "off")


def test_start_without_key_fails():
    from voice.live import LiveError

    with pytest.raises(LiveError):
        LiveCallSession(LiveConfig(api_key=""), "sys").start()


# ── Autorizaciones habladas ───────────────────────────────────────────────────

@pytest.mark.parametrize("text,expected", [
    ("sí, autorízalo", "yes"),
    ("Sí, sí, adelante, hazlo por favor", "yes"),
    ("autorizo", "yes"),
    ("no, mejor no", "no"),
    ("cancélalo", "no"),
    ("no autorizo nada", "no"),
    ("¿qué hora es?", None),
    ("sí me gusta esa canción", None),
    ("", None),
])
def test_spoken_decision(text, expected):
    assert spoken_decision(text) == expected


@pytest.fixture
def no_exec(monkeypatch):
    calls = []
    monkeypatch.setattr(tt, "execute_terminal_command",
                        lambda cmd, timeout=12: calls.append(cmd) or {"ok": True, "returncode": 0, "output": "x", "cwd": "/"})
    return calls


def test_model_cannot_authorize_without_user_saying_yes(no_exec):
    box = CloeLiveToolbox()
    res = box.execute("usar_terminal", {"peticion": "borra eso", "comando": "rm -rf ~/Escritorio/viejo"}, {})
    assert "Autorización" in res["resultado"]
    # El modelo intenta autorizar, pero el usuario solo preguntó la hora
    res = box.execute("responder_autorizacion", {"autorizar": True}, {"last_user_text": "¿qué hora es?"})
    assert "No ejecuté nada" in res["resultado"]
    assert no_exec == []
    # Ahora sí lo dice el usuario
    res = box.execute("responder_autorizacion", {"autorizar": True}, {"last_user_text": "sí, autorizo"})
    assert "AUTORIZADO" in res["resultado"]
    assert len(no_exec) == 1


def test_user_cancel_wins_over_model(no_exec):
    box = CloeLiveToolbox()
    box.execute("usar_terminal", {"peticion": "mueve", "comando": "mv a b"}, {})
    res = box.execute("responder_autorizacion", {"autorizar": True}, {"last_user_text": "no, cancela"})
    assert "CANCELÓ" in res["resultado"]
    assert no_exec == [] and confirmation.get_pending() is None


def test_blocked_command_via_call(no_exec):
    res = CloeLiveToolbox().execute("usar_terminal", {"peticion": "limpia", "comando": "rm -rf ~"}, {})
    assert "BLOQUEADO" in res["resultado"] and no_exec == []


def test_safe_command_via_call(no_exec):
    res = CloeLiveToolbox().execute("usar_terminal", {"peticion": "mi ip", "comando": "ip -brief addr show"}, {})
    assert "EJECUTADO" in res["resultado"] and no_exec == ["ip -brief addr show"]


def test_dispatcher_tools_are_exposed_and_routed():
    class D:
        def run(self, name, args):
            return '{"success": true, "name": "%s"}' % name

    defs = [{"function": {"name": "spotify_pause", "description": "Pausa", "parameters": {"type": "object", "properties": {}}}}]
    box = CloeLiveToolbox(D(), defs)
    assert "spotify_pause" in {d["name"] for d in box.declarations()}
    assert box.execute("spotify_pause", {}, {}) == {"resultado": {"success": True, "name": "spotify_pause"}}


def test_system_instruction_has_call_style():
    text = build_call_system_instruction("Eres Cloe.")
    assert text.startswith("Eres Cloe.") and "LLAMADA DE VOZ" in text


# ── Integración de la sesión con un cliente Gemini falso ──────────────────────

class _FakeLiveSession:
    def __init__(self, turns):
        self.turns = list(turns)
        self.sent = []
        self.forever = asyncio.Event()

    async def send_realtime_input(self, **kw):
        self.sent.append(kw)

    async def send_tool_response(self, function_responses):
        self.sent.append({"tool_response": function_responses})

    async def receive(self):
        if self.turns:
            for msg in self.turns.pop(0):
                yield msg
            return
        await self.forever.wait()  # conexión abierta sin mensajes nuevos
        yield  # pragma: no cover


class _FakeConnect:
    def __init__(self, client, model):
        self.client, self.model = client, model

    async def __aenter__(self):
        self.client.attempts.append(self.model)
        if self.model in self.client.bad_models:
            raise Exception(f"1008 models/{self.model} is not found for API version v1beta")
        return self.client.session

    async def __aexit__(self, *exc):
        return False


def _fake_client_factory(session, bad_models=()):
    class FakeClient:
        attempts = []

        def __init__(self, api_key=None, http_options=None):
            FakeClient.session = session
            FakeClient.bad_models = set(bad_models)
            self.aio = NS(live=NS(connect=lambda model, config: _FakeConnect(FakeClient, model)))

    return FakeClient


class _FakeMic:
    def __init__(self):
        self.n = 0

    def read(self):
        import time as _t
        _t.sleep(0.01)
        self.n += 1
        return b"\x10\x00" * 640

    def stop(self):
        pass


def test_full_session_with_model_fallback(monkeypatch):
    genai = pytest.importorskip("google.genai")
    import time as _t

    audio_turn = [
        _msg(server_content=_sc(model_turn=NS(parts=[NS(inline_data=NS(data=b"\x01\x00" * 480))]),
                                output_transcription=NS(text="¡Hola! ¿Cómo estás?"))),
        _msg(server_content=_sc(turn_complete=True)),
    ]
    fake_session = _FakeLiveSession([audio_turn])
    FakeClient = _fake_client_factory(fake_session, bad_models={"modelo-a"})
    monkeypatch.setattr(genai, "Client", FakeClient)

    events = []
    cfg = LiveConfig(api_key="k", model="modelo-a", fallback_models=("modelo-b",), echo_cancel="off")
    s = LiveCallSession(cfg, "sys", on_event=lambda k, d: events.append((k, d)))
    s._speaker = FakeSpeaker()
    monkeypatch.setattr(s, "_setup_audio", lambda: setattr(s, "_mic", _FakeMic()))
    s.start()
    deadline = _t.monotonic() + 5
    while _t.monotonic() < deadline and not any(k == "cloe_text" and d.get("final") for k, d in events):
        _t.sleep(0.05)
    _t.sleep(0.3)  # deja pasar algo de audio del micro
    s.stop()

    assert FakeClient.attempts == ["modelo-a", "modelo-b"]
    assert ("info", {"message": "Conectada con modelo-b."}) in events
    assert s._speaker.written == [b"\x01\x00" * 480]
    assert ("cloe_text", {"text": "¡Hola! ¿Cómo estás?", "final": True}) in events
    assert fake_session.sent[0].get("text", "").startswith("Acabo de iniciar una llamada")
    audio_sent = [x["audio"] for x in fake_session.sent if "audio" in x]
    assert audio_sent and audio_sent[0].mime_type == "audio/pcm;rate=16000"
    assert events[-1] == ("state", {"state": "ended"})
    assert not any(k == "error" for k, _ in events)
    assert not s.running


def test_all_models_unavailable_reports_error(monkeypatch):
    genai = pytest.importorskip("google.genai")
    FakeClient = _fake_client_factory(_FakeLiveSession([]), bad_models={"modelo-a", "modelo-b"})
    monkeypatch.setattr(genai, "Client", FakeClient)
    events = []
    cfg = LiveConfig(api_key="k", model="modelo-a", fallback_models=("modelo-b",), echo_cancel="off")
    s = LiveCallSession(cfg, "sys", on_event=lambda k, d: events.append((k, d)))
    s._speaker = FakeSpeaker()
    monkeypatch.setattr(s, "_setup_audio", lambda: setattr(s, "_mic", _FakeMic()))
    s.start()
    s._thread.join(timeout=5)
    errors = [d["message"] for k, d in events if k == "error"]
    assert errors and "modelo-a" in errors[0] and "modelo-b" in errors[0]
    assert events[-1] == ("state", {"state": "ended"})
