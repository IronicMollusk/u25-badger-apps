from badgeware import run, screen, brushes, shapes, PixelFont, io
from urllib.urequest import urlopen
import time
import math
import network
import sys
import json

# ------------------------ Config ------------------------

TARGET_YEAR = 2025
TARGET_MONTH = 10
TARGET_DAY = 30
TARGET_HOUR = 16
TARGET_MINUTE = 10
TARGET_SECOND = 0

CUSTOM_MESSAGE = "Until I'm Home!"
CUSTOM_REACHED_MESSAGE = "You're Home!"

# WiFi
WIFI_TIMEOUT = 60
WIFI_PASSWORD = None
WIFI_SSID = None
wlan = None
_ticks_start = None
_connected = False

#Initialize rate limits to respect api's throttling
_last_tz_fetch = None
_last_time_fetch = None
#for both api's, set to 5 minutes:
TZ_FETCH_INTERVAL_MS = 5 * 60 * 1000
TIME_FETCH_INTERVAL_MS = 5 * 60 * 1000

# Step 1: get timezone id from your IP
TZ_API_URL = "http://ipwho.is/?fields=timezone"
# Step 2: get current time for that timezone
TIME_API_BY_ZONE = "https://www.timeapi.io/api/Time/current/zone?timeZone="

_time_synced = False
_fetched_unixtime = None
_fetch_ticks = None
_loading_msg = "Initializing..."
_state = "loading"  # "loading", "running"

# Fonts & colors
small_font = PixelFont.load("/system/assets/fonts/ark.ppf")
large_font = PixelFont.load("/system/assets/fonts/absolute.ppf")
bg = brushes.color(0, 0, 0)
fg = brushes.color(235, 245, 255)
accent = brushes.color(120, 40, 255)

# ------------------------ Helpers ------------------------

def ticks_now():
    """Return monotonic ticks in ms regardless of io.ticks being fn or value."""
    return io.ticks() if callable(io.ticks) else io.ticks

def _target_epoch():
    # mktime expects a tuple: (y, m, d, H, M, S, weekday, yearday)
    return time.mktime((TARGET_YEAR, TARGET_MONTH, TARGET_DAY,
                        TARGET_HOUR, TARGET_MINUTE, TARGET_SECOND, 0, 0))

def plural(n, singular, plural_word=None):
    return singular if n == 1 else (plural_word or singular + "s")

TARGET_EPOCH = _target_epoch()

def get_connection_details():
    """Load WIFI_SSID/WIFI_PASSWORD from /system/secrets.py"""
    global WIFI_SSID, WIFI_PASSWORD
    sys.path.insert(0, "/system")
    try:
        from secrets import WIFI_SSID as SSID
        try:
            from secrets import WIFI_PASSWORD as PWD
        except Exception:
            # allow WIFI_PASS alias
            from secrets import WIFI_PASS as PWD
        WIFI_SSID = SSID
        WIFI_PASSWORD = PWD
    except Exception:
        WIFI_SSID = None
        WIFI_PASSWORD = None
    finally:
        try:
            if sys.path and sys.path[0] == "/system":
                sys.path.pop(0)
        except Exception:
            pass
    return bool(WIFI_SSID and WIFI_PASSWORD)

def wlan_start():
    global wlan, _ticks_start, _connected

    if _connected:
        return True

    if _ticks_start is None:
        _ticks_start = ticks_now()

    # don’t bring up radio if no secrets
    if wlan is None:
        if not (WIFI_SSID and WIFI_PASSWORD):
            return False
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        if wlan.isconnected():
            _connected = True
            return True
        try:
            wlan.connect(WIFI_SSID, WIFI_PASSWORD)
        except Exception:
            pass

    _connected = wlan.isconnected()

    # still within timeout
    if (ticks_now() - _ticks_start) < (WIFI_TIMEOUT * 1000):
        return _connected

    return _connected

def _http_json(url):
    resp = None
    try:
        resp = urlopen(url)
        data = resp.read()
        return json.loads(data)
    except Exception:
        return None
    finally:
        try:
            if resp:
                resp.close()
        except Exception:
            pass

def _days_from_civil(y, m, d):
    """
    Howard Hinnant's days-from-civil algorithm.
    Returns number of days since 1970-01-01 (Unix epoch day 0).
    """
    y -= m <= 2
    era = y // 400 if y >= 0 else (y - 399) // 400
    yoe = y - era * 400
    mp = m + (12 if m <= 2 else -3)
    doy = (153 * mp + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + yoe // 400 + doy
    return era * 146097 + doe - 719468

def _unix_from_ymdhms_utc(y, m, d, H, M, S):
    """Compute Unix timestamp (seconds) from a UTC date/time (no timezone)."""
    days = _days_from_civil(y, m, d)
    return days * 86400 + H * 3600 + M * 60 + S

def _unix_from_local_and_offset(y, m, d, H, M, S, utc_offset_seconds):
    """
    Given a LOCAL time and UTC offset (in seconds), compute Unix time:
    epoch = (local civil seconds) - offset
    """
    return _unix_from_ymdhms_utc(y, m, d, H, M, S) - int(utc_offset_seconds)

# ------------------------ Time Sync ------------------------

def _get_timezone_id():
    """
    Use ipwho.is to get timezone id from current public IP.
    Returns e.g. 'America/Los_Angeles' or None.
    """
    data = _http_json(TZ_API_URL)
    if not data:
        return None
    tz = (data.get("timezone") or {}).get("id")
    return tz

def _get_time_for_zone(tzid):
    """
    Use timeapi.io to get current local time for a timezone.
    Returns (y,m,d,H,M,S, offset_seconds) or None.
    """
    if not tzid:
        return None
    # try HTTPS then (if needed) HTTP fallback (some firmwares)
    urls = [
        TIME_API_BY_ZONE + tzid,
        "http://www.timeapi.io/api/Time/current/zone?timeZone=" + tzid
    ]
    for url in urls:
        data = _http_json(url)
        if not data:
            continue
        try:
            y = int(data.get("year"))
            m = int(data.get("month"))
            d = int(data.get("day"))
            H = int(data.get("hour"))
            M = int(data.get("minute"))
            S = int(data.get("seconds") or data.get("second") or 0)
            # offset can be nested dict or string; prefer seconds if present
            off = data.get("currentUtcOffset")
            if isinstance(off, dict) and "seconds" in off:
                offset_seconds = int(off["seconds"])
            else:
                # fallback: parse "+HH:MM" / "-07:00"
                o = data.get("timeZoneOffset") or data.get("utcOffset") or data.get("offset") or "+00:00"
                sign = -1 if str(o).startswith("-") else 1
                hhmm = str(o).strip("+-").split(":")
                h_off = int(hhmm[0] or 0)
                m_off = int(hhmm[1] or 0)
                offset_seconds = sign * (h_off * 3600 + m_off * 60)
            return (y, m, d, H, M, S, offset_seconds)
        except Exception:
            continue
    return None

def fetch_current_time():
    global _time_synced, _fetched_unixtime, _fetch_ticks, _loading_msg
    global _last_tz_fetch, _last_time_fetch

    now_ticks = ticks_now()

    # 1) Maybe skip timezone lookup if we did it recently
    if _last_tz_fetch and (now_ticks - _last_tz_fetch) < TZ_FETCH_INTERVAL_MS:
        tzid = None  # we can reuse previous tzid (you’ll need to store it)
    else:
        _loading_msg = "Getting timezone..."
        tzid = _get_timezone_id()
        _last_tz_fetch = now_ticks

    if not tzid and not (_time_synced and _last_time_fetch and (now_ticks - _last_time_fetch) < TIME_FETCH_INTERVAL_MS):
        _loading_msg = "Timezone lookup failed"
        return False

    # 2) Maybe skip full time lookup if we recently did it
    if _last_time_fetch and (now_ticks - _last_time_fetch) < TIME_FETCH_INTERVAL_MS and _time_synced:
        _loading_msg = "Time already fresh"
        return True

    _loading_msg = "Getting local time..."
    t = _get_time_for_zone(tzid) if tzid else None
    if not t:
        _loading_msg = "Time lookup failed"
        return False

    y, m, d, H, M, S, offset_seconds = t
    epoch = _unix_from_local_and_offset(y, m, d, H, M, S, offset_seconds)

    _fetched_unixtime = int(epoch)
    _fetch_ticks = now_ticks
    _time_synced = True
    _last_time_fetch = now_ticks
    _loading_msg = "Time synced!"
    return True

def get_current_time():
    """Calculate current Unix timestamp from fetched base + elapsed ticks."""
    if not _time_synced:
        return None
    elapsed_ms = ticks_now() - _fetch_ticks
    return _fetched_unixtime + (elapsed_ms // 1000)

# ------------------------ UI Helpers ------------------------

def secs_to_dhms(s):
    if s < 0:
        s = 0
    days = s // 86400
    s = s % 86400
    hours = s // 3600
    s = s % 3600
    minutes = s // 60
    seconds = s % 60
    return int(days), int(hours), int(minutes), int(seconds)

def center_text(text, y, font, brush=fg):
    screen.font = font
    w, h = screen.measure_text(text)
    screen.brush = brush
    screen.text(text, 80 - (w / 2), y)

def draw_loading():
    """Draw loading screen while fetching time"""
    screen.brush = bg
    screen.draw(shapes.rectangle(0, 0, 160, 120))

    screen.font = small_font
    screen.brush = accent
    center_text("Countdown Timer", 40, small_font, accent)

    screen.brush = fg
    center_text(_loading_msg, 60, small_font)

    # Show B button hint
    screen.brush = brushes.color(150, 150, 150)
    screen.font = small_font
    w, _ = screen.measure_text("B: Exit")
    screen.text("B: Exit", 160 - w - 5, 108)

def draw_countdown():
    """Draw a stacked, chunky countdown: X Days, X Hours, X Minutes, X Seconds."""
    screen.brush = bg
    screen.draw(shapes.rectangle(0, 0, 160, 120))

    now = get_current_time()
    if now is None:
        screen.font = small_font
        screen.brush = brushes.color(255, 100, 100)
        center_text("Time not synced!", 60, small_font)
        return

    remaining = int(TARGET_EPOCH - now)
    days, hours, minutes, seconds = secs_to_dhms(remaining)

    # Event reached
    if remaining <= 0:
        screen.font = small_font
        screen.brush = brushes.color(255, 80, 80)
        center_text(CUSTOM_REACHED_MESSAGE, 56, small_font)
        return

    # Build lines
    lines = [
        f"{days} {plural(days, 'Day')},",
        f"{hours} {plural(hours, 'Hour')},",
        f"{minutes} {plural(minutes, 'Minute')},",
        f"{seconds} {plural(seconds, 'Second')}",
    ]

    # Fonts & brushes
    screen.font = large_font
    screen.brush = fg

    # Adjusted tighter vertical spacing (start higher and closer together)
    y_positions = [4, 28, 52, 76]

    for text, y in zip(lines, y_positions):
        w, _ = screen.measure_text(text)
        screen.text(text, 80 - (w / 2), y)

    # Custom message fits at bottom now
    screen.font = small_font
    screen.brush = brushes.color(180, 180, 180)
    center_text(CUSTOM_MESSAGE, 102, small_font)

# ------------------------ Main loop ------------------------

def update():
    global _state, _ticks_start, _loading_msg

    pressed = io.pressed

    # Exit button
    if io.BUTTON_B in pressed:
        return "/system/apps/menu"

    if _state == "loading":
        if _ticks_start is None:
            _ticks_start = ticks_now()

        if not get_connection_details():
            _loading_msg = "No WiFi config"
            draw_loading()
            return

        if not _connected:
            _loading_msg = "Connecting to WiFi..."
            wlan_start()
            draw_loading()
            return

        if not _time_synced:
            if fetch_current_time():
                _state = "running"

        draw_loading()

    elif _state == "running":
        draw_countdown()

if __name__ == "__main__":
    run(update)
