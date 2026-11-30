from datetime import datetime

import pytest

pytest.importorskip("dateutil")

from services.calendar_tools import parse_event_datetime  # noqa: E402

NOW = datetime(2026, 11, 29, 13, 0)  # domingo


@pytest.mark.parametrize("text,expected", [
    ("mañana a las 3pm", datetime(2026, 11, 30, 15, 0)),
    ("pasado mañana a las 10", datetime(2026, 12, 1, 10, 0)),
    ("el viernes a las 18:30", datetime(2026, 12, 4, 18, 30)),
    ("hoy a las 5 de la tarde", datetime(2026, 11, 29, 17, 0)),
    ("10 de junio a las 15:00", datetime(2027, 6, 10, 15, 0)),
    ("3 de diciembre", datetime(2026, 12, 3, 9, 0)),
    ("domingo a las 18:00", datetime(2026, 11, 29, 18, 0)),
    ("domingo a las 9 de la mañana", datetime(2026, 12, 6, 9, 0)),
    ("el próximo domingo a las 18", datetime(2026, 12, 6, 18, 0)),
    ("mañana al mediodía", datetime(2026, 11, 30, 12, 0)),
    ("2025-06-10 15:00", datetime(2025, 6, 10, 15, 0)),
    ("10/06/2025 15:00", datetime(2025, 6, 10, 15, 0)),
])
def test_parse(text, expected):
    assert parse_event_datetime(text, NOW) == expected


def test_invalid():
    assert parse_event_datetime("esto no es fecha", NOW) is None
    assert parse_event_datetime("", NOW) is None
