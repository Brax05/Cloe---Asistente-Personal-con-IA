import json

import pytest

from services import confirmation
from services.pc_control_tools import _has_desktop_entry, parse_volume_intent


@pytest.mark.parametrize("text,expected", [
    ("sube el volumen", ("up", 10)),
    ("súbele un poco al volumen", ("up", 10)),
    ("sube el volumen a 80", ("set", 80)),
    ("baja el volumen 20", ("down", 20)),
    ("baja el volumen al 10", ("set", 10)),
    ("pon el volumen al 50", ("set", 50)),
    ("volumen 30", ("set", 30)),
    ("más volumen", ("up", 10)),
    ("menos volumen por favor", ("down", 10)),
    ("silencia el pc", ("mute", None)),
    ("quita el silencio", ("unmute", None)),
    ("¿en cuánto está el volumen?", ("status", None)),
])
def test_volume_intent(text, expected):
    assert parse_volume_intent(text) == expected


@pytest.mark.parametrize("text", [
    "explícame más sobre el audio en Python",
    "pon el audio del video",
    "¿mi código trabaja bien con el sonido?",
    "¿qué es el sonido?",
])
def test_not_volume(text):
    assert parse_volume_intent(text) is None


@pytest.mark.parametrize("binary", ["poweroff", "rm", "bash", "systemctl", "reboot"])
def test_system_binaries_are_not_launchable_apps(binary):
    assert _has_desktop_entry(binary) is False


class _FakeGmail:
    pass


def test_gmail_send_requires_authorization(monkeypatch):
    import tools
    import services.gmail_tools as gm

    sent = []
    monkeypatch.setattr(gm, "send_email", lambda svc, to, subject, body: sent.append(to) or {"success": True, "message": "ok"})
    dispatcher = tools.ToolDispatcher({"gmail": _FakeGmail()})

    result = json.loads(dispatcher.run("gmail_send", {"to": "a@b.c", "subject": "Hola", "body": "Texto"}))
    assert result["pending_authorization"] is True
    assert sent == []

    note = confirmation.resolve_pending("autorizo")
    assert "AUTORIZADO" in note
    assert sent == ["a@b.c"]


def test_gmail_send_cancel(monkeypatch):
    import tools
    import services.gmail_tools as gm

    sent = []
    monkeypatch.setattr(gm, "send_email", lambda *a: sent.append(a) or {"success": True})
    dispatcher = tools.ToolDispatcher({"gmail": _FakeGmail()})
    dispatcher.run("gmail_send", {"to": "a@b.c", "subject": "Hola", "body": "Texto"})
    assert "CANCELÓ" in confirmation.resolve_pending("no")
    assert sent == []


def test_inline_tools_prompt_lists_tools():
    import tools

    prompt = tools.build_inline_tools_prompt(tools.TOOL_DEFINITIONS[:3])
    assert "spotify_now_playing" in prompt and '"name"' in prompt
    assert tools.build_inline_tools_prompt([]) == ""
