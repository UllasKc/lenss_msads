"""Stops this app after a stretch with no use, because Databricks Apps never stop on their own and
bill while running. Someone with CAN_MANAGE on the app starts it again (Compute -> Apps -> Start).

Use = a request from a signed-in person or service principal (the platform's proxy adds
x-forwarded-email); probes without an identity don't count. An answer still streaming, or an
evaluation run in progress, keeps the app up. The app stops itself with its own service principal,
which the deploy gives CAN_MANAGE on this app only.

LENSS_IDLE_STOP_MINUTES (0 = never) and LENSS_APP_NAME come from app.yaml. LENSS_IDLE_STOP_PAUSE,
e.g. "17:30-07:00 Asia/Kolkata", pauses the idle stop in those hours; empty = no pause.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import dbx
from .evals import eval_running
from .settings import APP_NAME

MINUTES = float(os.environ.get("LENSS_IDLE_STOP_MINUTES", "0") or 0)
CHECK_EVERY_S = 5 * 60
PAUSE = re.fullmatch(r"(\d{2}):(\d{2})-(\d{2}):(\d{2}) (\S+)", os.environ.get("LENSS_IDLE_STOP_PAUSE", ""))

_state = {"last_use": time.time(), "in_flight": 0, "stopping": False}


def paused() -> bool:
    """True inside the pause window (local time in its time zone; the window may cross midnight)."""
    if not PAUSE:
        return False
    fh, fm, th, tm, tz = PAUSE.groups()
    now = datetime.now(ZoneInfo(tz))
    cur, start, end = now.hour * 60 + now.minute, int(fh) * 60 + int(fm), int(th) * 60 + int(tm)
    return start <= cur < end if start < end else cur >= start or cur < end


def track_start(email: str | None) -> bool:
    if email:
        _state["last_use"] = time.time()
        _state["in_flight"] += 1
        return True
    return False


def track_end() -> None:
    _state["in_flight"] = max(0, _state["in_flight"] - 1)
    _state["last_use"] = time.time()


def idle_minutes() -> float:
    return (time.time() - _state["last_use"]) / 60


def start_idle_stop() -> None:
    if not MINUTES or not APP_NAME:
        print(f"[idle stop] off{' (app name unknown)' if not APP_NAME else ''}")
        return
    print(f"[idle stop] on: {APP_NAME} stops after {MINUTES:g} minutes without use"
          + (f", except {PAUSE.group(1)}:{PAUSE.group(2)}-{PAUSE.group(3)}:{PAUSE.group(4)} ({PAUSE.group(5)})" if PAUSE else ""))

    async def loop() -> None:
        while True:
            await asyncio.sleep(CHECK_EVERY_S)
            if _state["stopping"] or _state["in_flight"] > 0 or eval_running() or idle_minutes() < MINUTES:
                continue
            if paused():
                _state["last_use"] = time.time()   # paused hours: stay on; a full idle window once they end
                continue
            _state["stopping"] = True
            print(f"[idle stop] no use for {round(idle_minutes())} minutes: stopping {APP_NAME}")
            try:
                await dbx.api("POST", f"/api/2.0/apps/{APP_NAME}/stop", json_body={})
            except Exception as err:  # noqa: BLE001 -- most likely no CAN_MANAGE on the app: try again later
                print(f"[idle stop] could not stop the app: {err}")
                _state["last_use"] = time.time()
                _state["stopping"] = False

    asyncio.get_running_loop().create_task(loop())
