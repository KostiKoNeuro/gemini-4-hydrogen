"""Physics, taskbar walking AI, drag/toss velocity tracking, and idle sleep state machine."""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

PetState = Literal["idle", "walk", "grabbed", "tossed", "sleep", "eat", "react"]

IDLE_SLEEP_MS = 60_000
GRAVITY_PX_S2 = 1950.0
WALK_SPEED_PX_S = 78.0
TASKBAR_OVERLAP_PX = 8  # Sprite bottom padding so tentacles sit squarely on top of taskbar


@dataclass
class BoundsRect:
    left: float
    top: float
    right: float
    bottom: float


@dataclass
class PetSimulation:
    """Pure simulation state for the desktop pet, testable without Qt windows."""

    pet_size: int = 128
    # Baseline offset inside the 128x128 logical sprite (236/256 * 128 = 118)
    baseline_offset: float = 118.0
    x: float = 600.0
    y: float = 900.0
    vx: float = 0.0
    vy: float = 0.0
    facing_right: bool = True
    state: PetState = "walk"
    active_pose: str = "walk_1"

    # Timers & animation phases
    elapsed_s: float = 0.0
    state_timer_s: float = 0.0
    walk_phase_s: float = 0.0
    blink_timer_s: float = 3.2
    blink_duration_s: float = 0.0
    squash_timer_s: float = 0.0
    squash_amount: float = 0.0
    tilt_deg: float = 0.0

    # Sleep tracking
    manual_sleep: bool = False
    last_wake_time_ms: float = 0.0

    # Reaction tracking
    reaction_pose: str = "react_link"

    # Drag velocity ring buffer: entries of (time_s, x, y)
    drag_samples: deque[tuple[float, float, float]] = field(
        default_factory=lambda: deque(maxlen=12)
    )
    rng: random.Random = field(default_factory=random.Random)

    def foot_y(self) -> float:
        return self.y + self.baseline_offset

    def set_foot_y(self, floor_y: float) -> None:
        self.y = floor_y + TASKBAR_OVERLAP_PX - self.baseline_offset

    def start_grab(self, now_s: float) -> None:
        self.manual_sleep = False
        self.state = "grabbed"
        self.active_pose = "grabbed"
        self.vx = 0.0
        self.vy = 0.0
        self.tilt_deg = 0.0
        self.squash_timer_s = 0.0
        self.drag_samples.clear()
        self.drag_samples.append((now_s, self.x, self.y))

    def move_grab(self, new_x: float, new_y: float, now_s: float, virtual_bounds: BoundsRect) -> None:
        if self.state != "grabbed":
            return
        dx = new_x - self.x
        min_x = virtual_bounds.left - self.pet_size * 0.2
        max_x = virtual_bounds.right - self.pet_size * 0.8
        min_y = virtual_bounds.top
        max_y = virtual_bounds.bottom - self.pet_size * 0.5
        self.x = max(min_x, min(max_x, new_x))
        self.y = max(min_y, min(max_y, new_y))
        if abs(dx) > 1.5:
            self.facing_right = dx > 0
        # Gentle pendulum tilt opposite drag direction
        target_tilt = max(-22.0, min(22.0, -dx * 1.1))
        self.tilt_deg = self.tilt_deg * 0.6 + target_tilt * 0.4
        self.drag_samples.append((now_s, self.x, self.y))

    def release_grab(self, now_s: float, now_ms: float) -> None:
        if self.state != "grabbed":
            return
        self.last_wake_time_ms = now_ms
        vx, vy = self._compute_throw_velocity(now_s)
        self.vx = vx
        self.vy = vy
        self.state = "tossed"
        self.state_timer_s = 0.0
        if abs(vx) > 30.0:
            self.facing_right = vx > 0

    def _compute_throw_velocity(self, now_s: float) -> tuple[float, float]:
        # Use samples within the last 130ms for crisp responsive toss
        recent = [s for s in self.drag_samples if now_s - s[0] <= 0.13]
        if len(recent) < 2:
            recent = list(self.drag_samples)[-2:]
        if len(recent) < 2:
            return 0.0, 0.0

        t0, x0, y0 = recent[0]
        t1, x1, y1 = recent[-1]
        dt = max(0.016, t1 - t0)
        vx = (x1 - x0) / dt
        vy = (y1 - y0) / dt
        # Clamp extreme flick spikes while keeping throws punchy
        max_speed = 2400.0
        speed = math.hypot(vx, vy)
        if speed > max_speed:
            scale = max_speed / speed
            vx *= scale
            vy *= scale
        # Small release deadzone -> gentle drop
        if speed < 140.0:
            return vx * 0.35, min(0.0, vy * 0.35)
        return vx, vy

    def trigger_feed(self, now_ms: float, duration_s: float = 3.6) -> None:
        self.manual_sleep = False
        self.last_wake_time_ms = now_ms
        if self.state in ("grabbed", "tossed"):
            return
        self.state = "eat"
        self.active_pose = "eat"
        self.state_timer_s = duration_s
        self.vx = 0.0
        self.squash_timer_s = 0.25
        self.squash_amount = 0.12

    def trigger_sleep(self, manual: bool = True) -> None:
        if self.state in ("grabbed", "tossed"):
            return
        self.manual_sleep = manual
        self.state = "sleep"
        self.active_pose = "sleep"
        self.vx = 0.0
        self.vy = 0.0
        self.tilt_deg = 0.0

    def wake_up(self, now_ms: float, floor_y: float) -> None:
        self.manual_sleep = False
        self.last_wake_time_ms = now_ms
        if self.state == "sleep":
            self.set_foot_y(floor_y)
            self.state = "idle"
            self.active_pose = "idle"
            self.state_timer_s = 1.1
            self.squash_timer_s = 0.24
            self.squash_amount = -0.10

    def trigger_reaction(self, pose: str, duration_s: float, now_ms: float) -> None:
        self.manual_sleep = False
        self.last_wake_time_ms = now_ms
        if self.state in ("grabbed", "tossed"):
            return
        self.reaction_pose = pose
        self.state = "react"
        self.active_pose = pose
        self.state_timer_s = duration_s
        self.vx = 0.0
        self.squash_timer_s = 0.22
        self.squash_amount = 0.10

    def step(
        self,
        dt: float,
        *,
        surface_left: float,
        surface_right: float,
        surface_floor_y: float,
        virtual_bounds: BoundsRect,
        system_idle_ms: int,
        now_ms: float,
    ) -> None:
        dt = min(max(dt, 0.0), 0.05)
        self.elapsed_s += dt

        if self.squash_timer_s > 0.0:
            self.squash_timer_s = max(0.0, self.squash_timer_s - dt)

        # Update blink timer
        if self.blink_duration_s > 0.0:
            self.blink_duration_s = max(0.0, self.blink_duration_s - dt)
        else:
            self.blink_timer_s -= dt
            if self.blink_timer_s <= 0.0:
                self.blink_duration_s = 0.16
                self.blink_timer_s = self.rng.uniform(2.6, 5.2)

        # Auto-sleep check when untouched for 60s
        if (
            self.state in ("idle", "walk")
            and not self.manual_sleep
            and system_idle_ms >= IDLE_SLEEP_MS
            and (now_ms - self.last_wake_time_ms) >= IDLE_SLEEP_MS
        ):
            self.trigger_sleep(manual=False)

        target_floor_top = surface_floor_y + TASKBAR_OVERLAP_PX - self.baseline_offset
        min_walk_x = surface_left + 8.0
        max_walk_x = max(min_walk_x, surface_right - self.pet_size - 8.0)

        if self.state == "grabbed":
            self.active_pose = "grabbed"
            return

        if self.state == "tossed":
            self._step_tossed(dt, target_floor_top, virtual_bounds)
            return

        if self.state == "sleep":
            self.set_foot_y(surface_floor_y)
            self.x = max(min_walk_x, min(max_walk_x, self.x))
            self.tilt_deg = 0.0
            self.active_pose = "sleep"
            return

        if self.state == "eat":
            self.set_foot_y(surface_floor_y)
            self.tilt_deg = 0.0
            self.state_timer_s -= dt
            self.active_pose = "eat"
            if self.state_timer_s <= 0.0:
                self._enter_walk_or_idle()
            return

        if self.state == "react":
            self.set_foot_y(surface_floor_y)
            self.tilt_deg = 0.0
            self.state_timer_s -= dt
            self.active_pose = self.reaction_pose
            if self.state_timer_s <= 0.0:
                self._enter_walk_or_idle()
            return

        if self.state == "idle":
            self.set_foot_y(surface_floor_y)
            self.x = max(min_walk_x, min(max_walk_x, self.x))
            self.tilt_deg *= 0.8
            self.state_timer_s -= dt
            self.active_pose = "idle_blink" if self.blink_duration_s > 0.0 else "idle"
            if self.state_timer_s <= 0.0:
                self.state = "walk"
                self.state_timer_s = self.rng.uniform(4.5, 11.0)
                if self.x <= min_walk_x + 12:
                    self.facing_right = True
                elif self.x >= max_walk_x - 12:
                    self.facing_right = False
                elif self.rng.random() < 0.35:
                    self.facing_right = not self.facing_right
            return

        # Walking along the taskbar
        self.set_foot_y(surface_floor_y)
        self.tilt_deg *= 0.8
        direction = 1.0 if self.facing_right else -1.0
        self.x += direction * WALK_SPEED_PX_S * dt
        if self.x <= min_walk_x:
            self.x = min_walk_x
            self.facing_right = True
        elif self.x >= max_walk_x:
            self.x = max_walk_x
            self.facing_right = False

        self.walk_phase_s += dt * 4.6
        step_idx = int(self.walk_phase_s) % 2
        self.active_pose = "walk_1" if step_idx == 0 else "walk_2"

        self.state_timer_s -= dt
        if self.state_timer_s <= 0.0:
            self.state = "idle"
            self.state_timer_s = self.rng.uniform(2.0, 4.8)

    def _enter_walk_or_idle(self) -> None:
        self.state = "walk"
        self.state_timer_s = self.rng.uniform(5.0, 10.0)

    def _step_tossed(self, dt: float, target_floor_top: float, bounds: BoundsRect) -> None:
        self.vy += GRAVITY_PX_S2 * dt
        # Subtle air drag
        self.vx *= max(0.0, 1.0 - 0.35 * dt)
        self.x += self.vx * dt
        self.y += self.vy * dt

        min_x = bounds.left
        max_x = bounds.right - self.pet_size
        if self.x < min_x:
            self.x = min_x
            self.vx = abs(self.vx) * 0.62
            self.facing_right = True
        elif self.x > max_x:
            self.x = max_x
            self.vx = -abs(self.vx) * 0.62
            self.facing_right = False

        if self.y < bounds.top:
            self.y = bounds.top
            self.vy = abs(self.vy) * 0.55

        # Tilt along flight arc
        speed = math.hypot(self.vx, self.vy)
        if speed > 180.0:
            self.active_pose = "tossed"
            self.tilt_deg = max(-26.0, min(26.0, self.vx * 0.02))
        else:
            self.active_pose = "grabbed" if self.y < target_floor_top - 14.0 else "idle"
            self.tilt_deg *= 0.85

        # Taskbar / floor collision
        if self.y >= target_floor_top:
            self.y = target_floor_top
            if abs(self.vy) > 260.0:
                self.vy = -abs(self.vy) * 0.40
                self.vx *= 0.78
                self.squash_timer_s = 0.18
                self.squash_amount = 0.16
            else:
                self.vy = 0.0
                self.vx *= max(0.0, 1.0 - 8.5 * dt)
                if abs(self.vx) < 42.0:
                    self.vx = 0.0
                    self.tilt_deg = 0.0
                    self.squash_timer_s = 0.22
                    self.squash_amount = 0.14
                    self.state = "idle"
                    self.state_timer_s = 1.6
                    self.active_pose = "idle"
