"""Always-on-top, non-activating, per-pixel click-through PetWindow."""

from __future__ import annotations

import math
import time

from PySide6 import QtCore, QtGui, QtWidgets

from pet.physics import PetSimulation
from pet.sprites import PET_LOGICAL_SIZE, SpriteBank
from pet.win32 import (
    HTTRANSPARENT,
    MA_NOACTIVATE,
    WM_CLIPBOARDUPDATE,
    WM_MOUSEACTIVATE,
    WM_NCHITTEST,
    apply_overlay_styles,
    ensure_topmost,
    get_cursor_logical_pos,
    register_clipboard_listener,
    set_click_through,
    unregister_clipboard_listener,
    user32,
)

WINDOW_PAD = 12
WIDGET_SIZE = PET_LOGICAL_SIZE + WINDOW_PAD * 2


class PetOverlayWindow(QtWidgets.QWidget):
    """Floating desktop pet widget: topmost, non-activating, click-through around silhouette."""

    clipboard_changed = QtCore.Signal()
    context_menu_requested = QtCore.Signal(QtCore.QPoint)
    pet_poked = QtCore.Signal()

    def __init__(self, sprites: SpriteBank, sim: PetSimulation) -> None:
        super().__init__(
            None,
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.sprites = sprites
        self.sim = sim
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setFixedSize(WIDGET_SIZE, WIDGET_SIZE)

        self._grab_offset = QtCore.QPointF(PET_LOGICAL_SIZE / 2.0, PET_LOGICAL_SIZE / 2.0)
        self._clipboard_registered = False
        self._virtual_bounds_getter = None
        self._floor_y: float = 1032.0
        self._click_through_active = False

    def set_bounds_provider(self, fn) -> None:
        self._virtual_bounds_getter = fn

    def sync_position(self, floor_y: float) -> None:
        self._floor_y = floor_y
        self.move(int(round(self.sim.x - WINDOW_PAD)), int(round(self.sim.y - WINDOW_PAD)))

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        hwnd = int(self.winId())
        apply_overlay_styles(hwnd, click_through=False)
        if not self._clipboard_registered:
            self._clipboard_registered = register_clipboard_listener(hwnd)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self._clipboard_registered:
            unregister_clipboard_listener(int(self.winId()))
            self._clipboard_registered = False
        super().closeEvent(event)

    def nativeEvent(self, event_type: bytes, message: int):
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            import ctypes
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_MOUSEACTIVATE:
                return True, MA_NOACTIVATE
            if msg.message == WM_CLIPBOARDUPDATE:
                self.clipboard_changed.emit()
            if msg.message == WM_NCHITTEST and self.sim.state != "grabbed":
                pt = wintypes.POINT(
                    ctypes.c_short(msg.lParam & 0xFFFF).value,
                    ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value,
                )
                user32.ScreenToClient(int(self.winId()), ctypes.byref(pt))
                dpr = max(1.0, float(self.devicePixelRatioF()))
                is_hit = self.sprites.hit_test_alpha(
                    self.sim.active_pose,
                    self.sim.facing_right,
                    (pt.x / dpr) - WINDOW_PAD,
                    (pt.y / dpr) - WINDOW_PAD,
                    widget_size=PET_LOGICAL_SIZE,
                )
                if not is_hit:
                    return True, HTTRANSPARENT
        return super().nativeEvent(event_type, message)

    def update_click_through_from_cursor(self) -> None:
        """Pass clicks through whenever cursor is outside the pet's opaque silhouette."""
        hwnd = int(self.winId())
        if not hwnd:
            return
        if self.sim.state == "grabbed":
            if self._click_through_active:
                set_click_through(hwnd, False)
                self._click_through_active = False
            return

        cursor = get_cursor_logical_pos()
        local = self.mapFromGlobal(cursor)
        is_hit = self.sprites.hit_test_alpha(
            self.sim.active_pose,
            self.sim.facing_right,
            local.x() - WINDOW_PAD,
            local.y() - WINDOW_PAD,
            widget_size=PET_LOGICAL_SIZE,
        )
        want_pass_through = not is_hit
        if want_pass_through != self._click_through_active:
            set_click_through(hwnd, want_pass_through)
            self._click_through_active = want_pass_through

    def ensure_zorder(self) -> None:
        if self.isVisible():
            ensure_topmost(int(self.winId()))

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        local = event.position()
        is_hit = self.sprites.hit_test_alpha(
            self.sim.active_pose,
            self.sim.facing_right,
            local.x() - WINDOW_PAD,
            local.y() - WINDOW_PAD,
            widget_size=PET_LOGICAL_SIZE,
        )
        if not is_hit:
            event.ignore()
            return

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._grab_offset = QtCore.QPointF(local.x() - WINDOW_PAD, local.y() - WINDOW_PAD)
            self.sim.start_grab(time.monotonic())
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            self.update()
            event.accept()
            return

        if event.button() == QtCore.Qt.MouseButton.RightButton:
            self.context_menu_requested.emit(event.globalPosition().toPoint())
            event.accept()
            return

        event.ignore()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self.sim.state == "grabbed" and (event.buttons() & QtCore.Qt.MouseButton.LeftButton):
            gpos = event.globalPosition()
            new_x = gpos.x() - self._grab_offset.x()
            new_y = gpos.y() - self._grab_offset.y()
            bounds = self._virtual_bounds_getter() if self._virtual_bounds_getter else None
            if bounds is not None:
                self.sim.move_grab(new_x, new_y, time.monotonic(), bounds)
            self.sync_position(self._floor_y)
            self.update()
            event.accept()
            return

        local = event.position()
        is_hit = self.sprites.hit_test_alpha(
            self.sim.active_pose,
            self.sim.facing_right,
            local.x() - WINDOW_PAD,
            local.y() - WINDOW_PAD,
            widget_size=PET_LOGICAL_SIZE,
        )
        if is_hit:
            self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.sim.state == "grabbed":
            now_s = time.monotonic()
            self.sim.release_grab(now_s, now_s * 1000.0)
            self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.pet_poked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)

        pm = self.sprites.get_pixmap(self.sim.active_pose, self.sim.facing_right)

        # Compute dynamic ground shadow proximity (fades cleanly when airborne)
        dist_above_floor = max(0.0, (self._floor_y + 8.0) - self.sim.foot_y())
        shadow_strength = max(0.0, 1.0 - dist_above_floor / 220.0)
        if shadow_strength > 0.02:
            sh_w = 68.0 * (0.55 + 0.45 * shadow_strength)
            sh_h = 10.0 * (0.55 + 0.45 * shadow_strength)
            sh_alpha = int(85 * shadow_strength)
            sh_y = WINDOW_PAD + self.sim.baseline_offset - 5.0 + min(12.0, dist_above_floor)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(8, 15, 36, sh_alpha))
            painter.drawEllipse(
                QtCore.QPointF(WIDGET_SIZE / 2.0, sh_y),
                sh_w / 2.0,
                sh_h / 2.0,
            )

        # Compute squash/stretch, breathing, and walk bounce
        sx = 1.0
        sy = 1.0
        bob_y = 0.0
        if self.sim.state == "walk":
            bob_y = -abs(math.sin(self.sim.walk_phase_s * math.pi)) * 4.0
        elif self.sim.state == "sleep":
            breath = math.sin(self.sim.elapsed_s * 2.1) * 0.032
            sy = 1.0 + breath
            sx = 1.0 - breath * 0.6
        elif self.sim.state in ("idle", "react", "eat"):
            breath = math.sin(self.sim.elapsed_s * 3.0) * 0.018
            sy = 1.0 + breath
            sx = 1.0 - breath * 0.5

        if self.sim.squash_timer_s > 0.0:
            t = self.sim.squash_timer_s / 0.22
            s = self.sim.squash_amount * math.sin(min(1.0, t) * math.pi)
            sy *= max(0.75, 1.0 - s)
            sx *= 1.0 + s * 0.65

        # Anchor scaling at sprite bottom-center for grounded states, center when grabbed/tossed
        painter.save()
        if self.sim.state in ("grabbed", "tossed"):
            cx = WIDGET_SIZE / 2.0
            cy = WIDGET_SIZE / 2.0
            painter.translate(cx, cy)
            painter.rotate(self.sim.tilt_deg)
            painter.scale(sx, sy)
            painter.drawPixmap(
                QtCore.QRectF(
                    -PET_LOGICAL_SIZE / 2.0,
                    -PET_LOGICAL_SIZE / 2.0,
                    PET_LOGICAL_SIZE,
                    PET_LOGICAL_SIZE,
                ),
                pm,
                QtCore.QRectF(pm.rect()),
            )
        else:
            ax = WIDGET_SIZE / 2.0
            ay = WINDOW_PAD + self.sim.baseline_offset + bob_y
            painter.translate(ax, ay)
            painter.rotate(self.sim.tilt_deg * 0.5)
            painter.scale(sx, sy)
            painter.drawPixmap(
                QtCore.QRectF(
                    -PET_LOGICAL_SIZE / 2.0,
                    -self.sim.baseline_offset,
                    PET_LOGICAL_SIZE,
                    PET_LOGICAL_SIZE,
                ),
                pm,
                QtCore.QRectF(pm.rect()),
            )
        painter.restore()
