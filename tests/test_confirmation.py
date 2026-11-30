import pytest

from services import confirmation
from services.confirmation import PendingAction, parse_confirmation_reply


@pytest.mark.parametrize("text", [
    "autorizo el comando", "autorizo", "sí", "si", "Sí, hazlo!", "ok", "dale", "adelante",
    "confirmo", "envíalo", "bórrala", "claro, por favor",
])
def test_yes(text):
    assert parse_confirmation_reply(text) == "yes"


@pytest.mark.parametrize("text", ["cancelar comando", "no", "No, gracias", "cancela", "mejor no", "olvídalo"])
def test_no(text):
    assert parse_confirmation_reply(text) == "no"


@pytest.mark.parametrize("text", [
    "sí pero para mañana",
    "claro que me gusta el café",
    "borra la carpeta pruebas",
    "ok y ahora dime el clima",
    "para",            # antes cancelaba
    "hazlo para ver qué pasa en la terminal",
    "",
])
def test_not_a_reply(text):
    assert parse_confirmation_reply(text) is None


def _action(log):
    return PendingAction(
        kind="test",
        summary="acción de prueba",
        execute=lambda: log.append("run") or "ejecutada",
        cancel_note="cancelada",
    )


def test_execute_once():
    log = []
    confirmation.set_pending(_action(log))
    assert confirmation.resolve_pending("sí") == "ejecutada"
    assert confirmation.resolve_pending("sí") is None
    assert log == ["run"]


def test_expires(monkeypatch):
    log = []
    confirmation.set_pending(_action(log))
    pending = confirmation.get_pending()
    monkeypatch.setattr(pending, "created_at", pending.created_at - confirmation.PENDING_TTL_S - 1)
    assert confirmation.resolve_pending("sí") is None
    assert log == []


def test_new_pending_replaces_old():
    log_a, log_b = [], []
    confirmation.set_pending(_action(log_a))
    confirmation.set_pending(_action(log_b))
    confirmation.resolve_pending("sí")
    assert log_a == [] and log_b == ["run"]


def test_stale_button_does_not_pretend():
    note = confirmation.resolve_pending("autorizo el comando")
    assert "No hay ninguna acción pendiente" in note
