"""Main application orchestrator, system tray menu, and 60 FPS loop for Hydro."""

from __future__ import annotations

import os
import random
import time

from PySide6 import QtCore, QtGui, QtWidgets

from pet.bubble_window import BubbleOverlayWindow, ParticleOverlayWindow
from pet.clipboard_humor import react_to_clipboard
from pet.pet_window import PetOverlayWindow
from pet.physics import BoundsRect, PetSimulation
from pet.sprites import PET_LOGICAL_SIZE, SpriteBank
from pet.win32 import (
    get_clipboard_sequence,
    get_surface_for_point,
    get_system_idle_ms,
    get_virtual_bounds,
)

_FEED_QUIPS = [
    "Nom nom! Star-cracker power!",
    "8/8 tentacles recommend this snack!",
    "Crunch! Tastes like fresh pixels and cosmic berries!",
    "Best treat since 200 OK!",
]

_POKE_QUIPS = [
    "Hehe, tickles!",
    "Hey! Watch the dome—I'm thinking!",
    "Blub! Ready when you are!",
    "Careful, I'm aerodynamic if you toss me!",
]


class DesktopPetApp(QtCore.QObject):
    """Coordinates sprite rendering, physics, clipboard reactions, and tray actions."""

    def __init__(self, qt_app: QtWidgets.QApplication) -> None:
        super().__init__()
        self.qt_app = qt_app
        self.qt_app.setQuitOnLastWindowClosed(False)

        self.sprites = SpriteBank()
        surface = get_surface_for_point(600, 500)
        start_x = max(surface.left + 80, (surface.left + surface.right) / 2.0 - PET_LOGICAL_SIZE / 2.0)

        now_s = time.monotonic()
        self.sim = PetSimulation(
            pet_size=PET_LOGICAL_SIZE,
            x=start_x,
            facing_right=True,
            state="walk",
            state_timer_s=6.0,
            last_wake_time_ms=now_s * 1000.0,
        )
        self.sim.set_foot_y(surface.floor_y)

        self.pet_win = PetOverlayWindow(self.sprites, self.sim)
        self.pet_win.set_bounds_provider(self._get_virtual_bounds_rect)
        self.bubble_win = BubbleOverlayWindow()
        self.particle_win = ParticleOverlayWindow()

        self._last_tick_s = now_s
        self._zorder_accum_s = 0.0
        self._last_clip_seq = get_clipboard_sequence()
        self._last_clip_text = ""
        self._last_clip_ts = 0.0
        self._rng = random.Random()

        self._setup_tray_and_menu()
        self._connect_signals()

        self.pet_win.sync_position(surface.floor_y)
        self.pet_win.show()
        self.pet_win.update_click_through_from_cursor()

        # Subtle non-activating welcome greeting
        self.bubble_win.show_message(
            "Blub! Hydro reporting for duty on your taskbar!",
            badge="Hydro",
            duration_ms=4200,
        )

        self._tick_timer = QtCore.QTimer(self)
        self._tick_timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self._tick_timer.timeout.connect(self._on_tick)
        self._tick_timer.start(16)

    def _setup_tray_and_menu(self) -> None:
        self.menu = QtWidgets.QMenu()
        self.menu.setStyleSheet(
            """
            QMenu {
                background-color: #161E31;
                color: #F1F5F9;
                border: 1px solid #38BDF8;
                border-radius: 8px;
                padding: 6px 4px;
                font-family: "Segoe UI Variable Text", "Segoe UI";
                font-size: 10pt;
            }
            QMenu::item {
                padding: 7px 22px 7px 14px;
                border-radius: 5px;
            }
            QMenu::item:selected {
                background-color: #2563EB;
                color: #FFFFFF;
            }
            QMenu::separator {
                height: 1px;
                background: rgba(148, 163, 184, 0.35);
                margin: 5px 10px;
            }
            """
        )

        self.action_feed = QtGui.QAction("Feed", self.menu)
        self.action_sleep = QtGui.QAction("Put to sleep", self.menu)
        self.action_sleep.setCheckable(True)
        self.action_exit = QtGui.QAction("Exit", self.menu)

        self.menu.addAction(self.action_feed)
        self.menu.addAction(self.action_sleep)
        self.menu.addSeparator()
        self.menu.addAction(self.action_exit)

        self.tray = QtWidgets.QSystemTrayIcon(self.sprites.load_tray_icon(), self)
        self.tray.setToolTip("Hydro — Cosmic Octopus Pet")
        self.tray.setContextMenu(self.menu)
        self.tray.show()

    def _connect_signals(self) -> None:
        self.action_feed.triggered.connect(self.feed_pet)
        self.action_sleep.triggered.connect(self.toggle_sleep)
        self.action_exit.triggered.connect(self.exit_app)

        self.tray.activated.connect(self._on_tray_activated)
        self.pet_win.context_menu_requested.connect(self._show_context_menu)
        self.pet_win.pet_poked.connect(self._on_pet_poked)
        self.pet_win.clipboard_changed.connect(self._on_clipboard_changed)
        self.qt_app.clipboard().dataChanged.connect(self._on_clipboard_changed)

    def _get_virtual_bounds_rect(self) -> BoundsRect:
        vb = get_virtual_bounds()
        return BoundsRect(
            left=float(vb.left()),
            top=float(vb.top()),
            right=float(vb.left() + vb.width()),
            bottom=float(vb.top() + vb.height()),
        )

    def _on_tray_activated(self, reason: QtWidgets.QSystemTrayIcon.ActivationReason) -> None:
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            self._on_pet_poked()

    def _show_context_menu(self, global_pos: QtCore.QPoint) -> None:
        self.action_sleep.setChecked(self.sim.state == "sleep")
        self.menu.popup(global_pos)

    def feed_pet(self) -> None:
        now_ms = time.monotonic() * 1000.0
        self.sim.trigger_feed(now_ms, duration_s=3.6)
        self.action_sleep.setChecked(False)
        self.particle_win.spawn_snack_burst()
        self.bubble_win.show_message(
            self._rng.choice(_FEED_QUIPS),
            badge="Snack Time",
            duration_ms=3600,
        )
        self.pet_win.repaint()

    def toggle_sleep(self, checked: bool | None = None) -> None:
        if checked is None:
            checked = self.sim.state != "sleep"

        if checked:
            self.sim.trigger_sleep(manual=True)
            self.action_sleep.setChecked(True)
            self.bubble_win.show_message(
                "Curled up on the taskbar... wake me with snacks!",
                badge="Sleepy",
                duration_ms=2400,
            )
        else:
            surface = get_surface_for_point(
                self.sim.x + PET_LOGICAL_SIZE / 2.0,
                self.sim.y + PET_LOGICAL_SIZE / 2.0,
            )
            self.sim.wake_up(time.monotonic() * 1000.0, surface.floor_y)
            self.action_sleep.setChecked(False)
            self.bubble_win.show_message(
                "Yaaawn! Eight arms back online!",
                badge="Awake",
                duration_ms=2800,
            )
        self.pet_win.repaint()

    def _on_pet_poked(self) -> None:
        now_ms = time.monotonic() * 1000.0
        surface = get_surface_for_point(
            self.sim.x + PET_LOGICAL_SIZE / 2.0,
            self.sim.y + PET_LOGICAL_SIZE / 2.0,
        )
        if self.sim.state == "sleep":
            self.sim.wake_up(now_ms, surface.floor_y)
            self.action_sleep.setChecked(False)
        else:
            self.sim.last_wake_time_ms = now_ms
            self.sim.squash_timer_s = 0.22
            self.sim.squash_amount = -0.14
        self.bubble_win.show_message(
            self._rng.choice(_POKE_QUIPS),
            badge="Hydro",
            duration_ms=2800,
        )

    def _on_clipboard_changed(self) -> None:
        seq = get_clipboard_sequence()
        if seq == self._last_clip_seq:
            return
        self._last_clip_seq = seq

        clip = self.qt_app.clipboard()
        mime = clip.mimeData()
        if mime is None or not mime.hasText():
            return

        text = clip.text()
        if not text or not text.strip():
            return

        now_s = time.monotonic()
        if text == self._last_clip_text and (now_s - self._last_clip_ts) < 0.35:
            return
        self._last_clip_text = text
        self._last_clip_ts = now_s

        reaction = react_to_clipboard(text, self._rng)
        self.sim.trigger_reaction(reaction.pose, reaction.duration_ms / 1000.0, now_s * 1000.0)
        self.action_sleep.setChecked(False)

        badge_map = {
            "link": "Link Spotter",
            "code": "Code Sniffer",
            "number": "Math Tentacles",
            "long_text": "Novel Alert",
            "short_text": "Clipboard",
        }
        self.bubble_win.show_message(
            reaction.quip,
            badge=badge_map.get(reaction.kind, "Clipboard"),
            duration_ms=reaction.duration_ms,
        )
        self.pet_win.repaint()

    def _on_tick(self) -> None:
        now_s = time.monotonic()
        dt = min(max(now_s - self._last_tick_s, 0.001), 0.05)
        self._last_tick_s = now_s

        center_x = self.sim.x + PET_LOGICAL_SIZE / 2.0
        center_y = self.sim.y + PET_LOGICAL_SIZE / 2.0
        surface = get_surface_for_point(center_x, center_y)
        vbounds = self._get_virtual_bounds_rect()
        sys_idle_ms = get_system_idle_ms()

        prev_state = self.sim.state
        self.sim.step(
            dt,
            surface_left=float(surface.left),
            surface_right=float(surface.right),
            surface_floor_y=float(surface.floor_y),
            virtual_bounds=vbounds,
            system_idle_ms=sys_idle_ms,
            now_ms=now_s * 1000.0,
        )
        if self.sim.state == "sleep" and prev_state != "sleep":
            self.action_sleep.setChecked(True)
        elif self.sim.state != "sleep" and prev_state == "sleep":
            self.action_sleep.setChecked(False)

        self.pet_win.sync_position(float(surface.floor_y))
        self.pet_win.update_click_through_from_cursor()
        self.pet_win.update()

        screen = QtGui.QGuiApplication.screenAt(
            QtCore.QPoint(int(round(center_x)), int(round(center_y)))
        ) or QtGui.QGuiApplication.primaryScreen()
        screen_rect = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1920, 1032)

        bubble_anchor_y = self.sim.y + (38.0 if self.sim.state == "sleep" else 8.0)
        self.bubble_win.step(dt, self.sim.x + PET_LOGICAL_SIZE / 2.0, bubble_anchor_y, screen_rect)
        self.particle_win.step(
            dt,
            self.sim.state,
            self.sim.x + PET_LOGICAL_SIZE / 2.0,
            self.sim.y,
            bubble_visible=self.bubble_win.isVisible(),
        )

        # Periodically keep topmost over Windows 11 taskbar/popups without activating
        self._zorder_accum_s += dt
        if self._zorder_accum_s >= 0.65:
            self._zorder_accum_s = 0.0
            self.pet_win.ensure_zorder()
            self.bubble_win.ensure_zorder()
            self.particle_win.ensure_zorder()

    def exit_app(self) -> None:
        self._tick_timer.stop()
        self.tray.hide()
        self.bubble_win.close()
        self.particle_win.close()
        self.pet_win.close()
        self.qt_app.quit()


def run() -> int:
    # Ensure clean high-DPI scaling on Windows 11
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    qt_app = QtWidgets.QApplication([])
    qt_app.setApplicationName("Hydro Desktop Pet")
    qt_app.setOrganizationName("HydroPet")
    controller = DesktopPetApp(qt_app)
    # Keep controller alive for the event loop
    qt_app._pet_controller = controller  # type: ignore[attr-defined]
    return qt_app.exec()
