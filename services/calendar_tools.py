import os
import re
from datetime import datetime, timedelta
from dateutil import parser as dateparser
import pytz


def _tz() -> pytz.BaseTzInfo:
    return pytz.timezone(os.getenv("TIMEZONE", "America/Mexico_City"))


_WEEKDAYS_ES = {
    "lunes": 0, "martes": 1, "miercoles": 2, "miércoles": 2, "jueves": 3,
    "viernes": 4, "sabado": 5, "sábado": 5, "domingo": 6,
}
_MONTHS_ES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}


_TIME_SUFFIX = r"(a\.?\s?m\.?|p\.?\s?m\.?|hrs?|horas?|de\s+la\s+(?:mañana|manana|tarde|noche|madrugada))?"


def _parse_time_es(text: str) -> tuple[int, int] | None:
    """Extrae la hora: 'a las 3pm', 'a las 15:30', 'a las 3 de la tarde', '15:00', 'al mediodía'."""
    low = text.lower()
    if re.search(r"\bmediod[ií]a\b", low):
        return 12, 0
    if re.search(r"\bmedianoche\b", low):
        return 0, 0
    m = (
        re.search(r"\ba\s+las?\s+(\d{1,2})(?::(\d{2}))?\s*" + _TIME_SUFFIX, low)
        or re.search(r"\b(\d{1,2}):(\d{2})\s*" + _TIME_SUFFIX, low)
        or re.search(r"\b(\d{1,2})()\s*(a\.?\s?m\.?|p\.?\s?m\.?|de\s+la\s+(?:mañana|manana|tarde|noche|madrugada))", low)
    )
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    suffix = (m.group(3) or "").replace(".", "").replace(" ", "")
    if suffix.startswith("pm") or "tarde" in suffix or "noche" in suffix:
        if hour < 12:
            hour += 12
    elif (suffix.startswith("am") or "mañana" in suffix or "manana" in suffix or "madrugada" in suffix) and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def parse_event_datetime(date_str: str, now: datetime | None = None) -> datetime | None:
    """
    Interpreta fechas en español o ISO: 'mañana a las 3pm', 'pasado mañana a las 10',
    'el viernes a las 18:30', 'hoy a las 5 de la tarde', '10 de junio a las 15:00',
    '2025-06-10 15:00', '10/06/2025 15:00'. Devuelve un datetime naive o None.
    """
    raw = (date_str or "").strip()
    if not raw:
        return None
    now = now or datetime.now()
    low = raw.lower()

    base: datetime | None = None
    if re.search(r"\bpasado\s+ma[ñn]ana\b", low):
        base = now + timedelta(days=2)
    elif re.search(r"\bma[ñn]ana\b", low) and not re.search(r"de\s+la\s+ma[ñn]ana", low):
        base = now + timedelta(days=1)
    elif re.search(r"\bhoy\b|\besta\s+(?:tarde|noche)\b", low):
        base = now
    else:
        for name, wd in _WEEKDAYS_ES.items():
            if re.search(rf"\b{name}\b", low):
                delta = (wd - now.weekday()) % 7
                if delta == 0:
                    # Mismo día de la semana: hoy si la hora aún no pasó, si no la semana siguiente
                    t_today = _parse_time_es(low) or (9, 0)
                    passed = (t_today[0], t_today[1]) <= (now.hour, now.minute)
                    if passed or re.search(r"\b(?:pr[oó]ximo|siguiente|que\s+viene)\b", low):
                        delta = 7
                base = now + timedelta(days=delta)
                break
        if base is None:
            m_month = re.search(r"\b(\d{1,2})\s+de\s+(" + "|".join(_MONTHS_ES) + r")(?:\s+(?:de|del)\s+(\d{4}))?", low)
            if m_month:
                day = int(m_month.group(1))
                month = _MONTHS_ES[m_month.group(2)]
                year = int(m_month.group(3)) if m_month.group(3) else now.year
                try:
                    base = now.replace(year=year, month=month, day=day)
                except ValueError:
                    return None
                if not m_month.group(3) and base.date() < now.date():
                    base = base.replace(year=year + 1)

    if base is not None:
        t = _parse_time_es(low)
        hour, minute = t if t else (9, 0)
        return base.replace(hour=hour, minute=minute, second=0, microsecond=0)

    # ISO u otros formatos numéricos (día primero, como se escribe en español)
    try:
        iso_like = bool(re.match(r"^\d{4}-\d{1,2}-\d{1,2}", raw))
        parsed = dateparser.parse(raw, dayfirst=not iso_like)
    except (ValueError, OverflowError):
        parsed = None
    if parsed is not None:
        return parsed.replace(tzinfo=None) if parsed.tzinfo is None else parsed
    return None


def get_calendar_service(creds):
    from googleapiclient.discovery import build

    return build("calendar", "v3", credentials=creds)


def get_today_events(service) -> dict:
    tz = _tz()
    now = datetime.now(tz)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = now.replace(hour=23, minute=59, second=59, microsecond=0)
    try:
        result = service.events().list(
            calendarId="primary",
            timeMin=start.isoformat(),
            timeMax=end.isoformat(),
            singleEvents=True,
            orderBy="startTime",
        ).execute()
        events = result.get("items", [])
        return {"success": True, "events": _format_events(events), "count": len(events)}
    except Exception as e:
        return {"success": False, "error": str(e)}


def get_upcoming_events(service, days: int = 7) -> dict:
    tz = _tz()
    now = datetime.now(tz)
    end = now + timedelta(days=max(1, min(int(days or 7), 60)))
    try:
        result = service.events().list(
            calendarId="primary",
            timeMin=now.isoformat(),
            timeMax=end.isoformat(),
            maxResults=15,
            singleEvents=True,
            orderBy="startTime",
        ).execute()
        events = result.get("items", [])
        return {"success": True, "events": _format_events(events), "count": len(events)}
    except Exception as e:
        return {"success": False, "error": str(e)}


def create_event(service, title: str, date_str: str, duration_minutes: int = 60, description: str = "") -> dict:
    tz = _tz()
    try:
        start = parse_event_datetime(date_str, datetime.now(tz).replace(tzinfo=None))
        if start is None:
            return {"success": False, "error": f"No pude interpretar la fecha: '{date_str}'"}
        if start.tzinfo is None:
            start = tz.localize(start)
        end = start + timedelta(minutes=max(5, int(duration_minutes or 60)))
        event_body = {
            "summary": title,
            "description": description,
            "start": {"dateTime": start.isoformat(), "timeZone": str(tz)},
            "end": {"dateTime": end.isoformat(), "timeZone": str(tz)},
        }
        created = service.events().insert(calendarId="primary", body=event_body).execute()
        return {
            "success": True,
            "message": f"Evento creado: '{title}' el {start.strftime('%d/%m/%Y a las %H:%M')}",
            "link": created.get("htmlLink", ""),
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def _format_events(events: list) -> str:
    if not events:
        return "No hay eventos."
    lines = []
    for e in events:
        raw = e["start"].get("dateTime", e["start"].get("date", ""))
        try:
            dt = dateparser.parse(raw)
            label = dt.strftime("%d/%m %H:%M") if "T" in raw else dt.strftime("%d/%m (todo el día)")
        except Exception:
            label = raw
        lines.append(f"• {label} — {e.get('summary', 'Sin título')}")
    return "\n".join(lines)
