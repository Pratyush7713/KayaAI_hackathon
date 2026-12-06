"""Simulated business clock.

Real procurement runs over days. The simulation runs the same steps on a faster clock
(default: 1 business day = 2 real minutes) so a demo shows quotes arriving, negotiations
and deliveries without waiting a week. `advance()` fast-forwards for demos and tests.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

DEFAULT_SPEED = 86400 / 120  # simulated seconds per real second (1 day = 2 min)
DEFAULT_START = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)


class SimClock:
    def __init__(self, state: dict[str, Any]):
        self.s = state
        self.s.setdefault("real_epoch", time.time())
        self.s.setdefault("sim_epoch", DEFAULT_START.timestamp())
        self.s.setdefault("speed", DEFAULT_SPEED)
        self.s.setdefault("offset_s", 0.0)
        self.s.setdefault("paused", False)

    def now(self) -> datetime:
        if self.s["paused"]:
            elapsed = self.s.get("paused_elapsed", 0.0)
        else:
            elapsed = (time.time() - self.s["real_epoch"]) * self.s["speed"]
        return datetime.fromtimestamp(self.s["sim_epoch"] + elapsed + self.s["offset_s"], tz=timezone.utc)

    def advance(self, days: float) -> datetime:
        self.s["offset_s"] += days * 86400
        return self.now()

    def set_speed(self, sim_seconds_per_real_second: float) -> None:
        # Re-anchor so changing speed doesn't jump the clock.
        now = self.now().timestamp()
        self.s.update(real_epoch=time.time(), sim_epoch=now, offset_s=0.0, speed=float(sim_seconds_per_real_second))

    def pause(self, paused: bool) -> None:
        if paused and not self.s["paused"]:
            self.s["paused_elapsed"] = (time.time() - self.s["real_epoch"]) * self.s["speed"]
            self.s["paused"] = True
        elif not paused and self.s["paused"]:
            now = self.now().timestamp()
            self.s.update(real_epoch=time.time(), sim_epoch=now, offset_s=0.0, paused=False)

    def view(self) -> dict[str, Any]:
        day_real_s = 86400 / self.s["speed"] if self.s["speed"] else None
        return {"now": self.now().isoformat(), "speed": self.s["speed"], "paused": self.s["paused"],
                "one_day_real_seconds": round(day_real_s, 1) if day_real_s else None}


def add_days(t: datetime, days: float) -> datetime:
    return t + timedelta(days=days)
