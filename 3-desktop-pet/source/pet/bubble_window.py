"""Click-through Fluent-style speech bubble and floating particles overlay."""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6 import QtCore, QtGui, QtWidgets

from pet.win32 import apply_overlay_styles, ensure_topmost


@dataclass
class FloatingParticle:
    x: float
    y: float
    vx: float
    vy: float
    age: float
    lifetime: float
    kind: str  # "zzz" | "star" | "heart"
    text: str
    size: float


class BubbleOverlayWindow(QtWidgets.QWidget):
    """Always-on-top, never-activating, 100% click-through speech bubble & particle layer."""

    def __init__(self) -> None:
        super().__init__(
            None,
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
            | QtCore.Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._text: str = ""
        self._badge: str = ""
        self._remaining_s: float = 0.0
        self._total_s: float = 1.0
        self._opacity: float = 0.0
        self._anchor_x: int = 400
        self._anchor_y: int = 800
        self._pointer_dx: int = 0
        self._pointer_on_top: bool = False

        self._font = QtGui.QFont("Segoe UI Variable Text", 10)
        if not QtGui.QFontInfo(self._font).exactMatch():
            self._font = QtGui.QFont("Segoe UI", 10)
        self._font.setWeight(QtGui.QFont.Weight.DemiBold)

        self._badge_font = QtGui.QFont(self._font)
        self._badge_font.setPointSize(8)
        self._badge_font.setWeight(QtGui.QFont.Weight.Bold)

        self.resize(300, 110)

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        apply_overlay_styles(int(self.winId()), click_through=True)

    def show_message(self, text: str, badge: str = "", duration_ms: int = 5000) -> None:
        self._text = text.strip()
        self._badge = badge.strip().upper()
        self._total_s = max(1.0, duration_ms / 1000.0)
        self._remaining_s = self._total_s
        self._recompute_layout()
        if not self.isVisible():
            self.show()
            apply_overlay_styles(int(self.winId()), click_through=True)
        self.update()

    def clear_message(self) -> None:
        self._remaining_s = 0.0
        self._opacity = 0.0
        if self.isVisible():
            self.hide()

    def step(self, dt: float, pet_center_x: float, pet_top_y: float, screen_rect: QtCore.QRect) -> None:
        if self._remaining_s <= 0.0:
            if self._opacity > 0.01:
                self._opacity = max(0.0, self._opacity - dt * 5.0)
                self.update()
            elif self.isVisible():
                self.hide()
            return

        self._remaining_s = max(0.0, self._remaining_s - dt)
        # Fade in fast, fade out smoothly over the last 0.45s
        if self._remaining_s < 0.45:
            self._opacity = max(0.0, self._remaining_s / 0.45)
        else:
            self._opacity = min(1.0, self._opacity + dt * 8.0)

        self._anchor_x = int(round(pet_center_x))
        self._anchor_y = int(round(pet_top_y))
        self._position_near_pet(screen_rect)
        self.update()

    def ensure_zorder(self) -> None:
        if self.isVisible():
            ensure_topmost(int(self.winId()))

    def _recompute_layout(self) -> None:
        metrics = QtGui.QFontMetrics(self._font)
        max_text_w = 246
        rect = metrics.boundingRect(
            QtCore.QRect(0, 0, max_text_w, 400),
            QtCore.Qt.TextFlag.TextWordWrap,
            self._text,
        )
        badge_h = 17 if self._badge else 0
        card_w = max(124, min(286, rect.width() + 28))
        card_h = max(42, rect.height() + 18 + badge_h)
        self._card_size = QtCore.QSize(card_w, card_h)
        self.resize(card_w + 16, card_h + 22)

    def _position_near_pet(self, screen_rect: QtCore.QRect) -> None:
        if not hasattr(self, "_card_size"):
            self._recompute_layout()
        cw, ch = self._card_size.width(), self._card_size.height()
        win_w, win_h = self.width(), self.height()

        desired_x = self._anchor_x - win_w // 2
        min_x = screen_rect.left() + 6
        max_x = screen_rect.left() + screen_rect.width() - win_w - 6
        clamped_x = max(min_x, min(max_x, desired_x))

        # Place above the pet unless pet is tossed near top of screen
        above_y = self._anchor_y - ch - 12
        if above_y >= screen_rect.top() + 6:
            self._pointer_on_top = False
            final_y = above_y
        else:
            self._pointer_on_top = True
            final_y = self._anchor_y + 120

        self._pointer_dx = max(
            -(cw // 2 - 18), min(cw // 2 - 18, self._anchor_x - (clamped_x + win_w // 2))
        )
        self.move(int(clamped_x), int(final_y))

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        if self._opacity <= 0.01 or not self._text:
            return

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(self._opacity)

        cw, ch = self._card_size.width(), self._card_size.height()
        card_x = (self.width() - cw) / 2.0
        card_y = 14.0 if self._pointer_on_top else 4.0
        card_rect = QtCore.QRectF(card_x, card_y, cw, ch)

        # Subtle soft drop glow
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(6, 12, 28, 70))
        painter.drawRoundedRect(card_rect.translated(0, 3), 15, 15)

        # Speech tail + card union
        tip_x = card_rect.center().x() + self._pointer_dx
        path = QtGui.QPainterPath()
        path.addRoundedRect(card_rect, 14, 14)

        tri = QtGui.QPolygonF()
        if self._pointer_on_top:
            tri.append(QtCore.QPointF(tip_x - 7, card_rect.top() + 1))
            tri.append(QtCore.QPointF(tip_x, card_rect.top() - 9))
            tri.append(QtCore.QPointF(tip_x + 7, card_rect.top() + 1))
        else:
            tri.append(QtCore.QPointF(tip_x - 7, card_rect.bottom() - 1))
            tri.append(QtCore.QPointF(tip_x, card_rect.bottom() + 9))
            tri.append(QtCore.QPointF(tip_x + 7, card_rect.bottom() - 1))
        tri_path = QtGui.QPainterPath()
        tri_path.addPolygon(tri)
        bubble_shape = path.united(tri_path)

        # Frosted dark cosmic slate fill + cyan border
        painter.setBrush(QtGui.QColor(18, 25, 44, 236))
        painter.setPen(QtGui.QPen(QtGui.QColor(56, 189, 248, 200), 1.6))
        painter.drawPath(bubble_shape)

        text_top = card_rect.top() + 10
        if self._badge:
            painter.setFont(self._badge_font)
            painter.setPen(QtGui.QColor(103, 232, 249))
            painter.drawText(
                QtCore.QRectF(card_rect.left() + 14, text_top - 1, cw - 28, 16),
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                self._badge,
            )
            text_top += 18

        painter.setFont(self._font)
        painter.setPen(QtGui.QColor(241, 245, 249))
        painter.drawText(
            QtCore.QRectF(card_rect.left() + 14, text_top, cw - 28, card_rect.bottom() - text_top - 8),
            QtCore.Qt.TextFlag.TextWordWrap | QtCore.Qt.AlignmentFlag.AlignLeft,
            self._text,
        )


class ParticleOverlayWindow(QtWidgets.QWidget):
    """Lightweight click-through particle overlay (floating Zzz while asleep, stars when fed)."""

    def __init__(self) -> None:
        super().__init__(
            None,
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
            | QtCore.Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.resize(160, 140)
        self._particles: list[FloatingParticle] = []
        self._spawn_accum_s: float = 0.0
        self._font = QtGui.QFont("Segoe UI", 11, QtGui.QFont.Weight.Bold)

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        apply_overlay_styles(int(self.winId()), click_through=True)

    def spawn_snack_burst(self) -> None:
        symbols = ("★", "✦", "♥", "✧")
        for idx, sym in enumerate(symbols):
            angle = -math.pi * 0.8 + idx * 0.45
            self._particles.append(
                FloatingParticle(
                    x=80.0 + (idx - 1.5) * 14.0,
                    y=98.0,
                    vx=math.cos(angle) * 28.0,
                    vy=-48.0 - idx * 6.0,
                    age=0.0,
                    lifetime=1.15,
                    kind="star",
                    text=sym,
                    size=12.0,
                )
            )
        if not self.isVisible():
            self.show()
            apply_overlay_styles(int(self.winId()), click_through=True)

    def step(
        self,
        dt: float,
        state: str,
        pet_center_x: float,
        pet_top_y: float,
        bubble_visible: bool = False,
    ) -> None:
        if state == "sleep" and not bubble_visible:
            self._spawn_accum_s += dt
            if self._spawn_accum_s >= 0.85:
                self._spawn_accum_s = 0.0
                self._particles.append(
                    FloatingParticle(
                        x=108.0,
                        y=114.0,
                        vx=15.0,
                        vy=-30.0,
                        age=0.0,
                        lifetime=1.9,
                        kind="zzz",
                        text="z",
                        size=10.5,
                    )
                )
        elif state == "sleep":
            # Drift gently beside the sleeping dome so Zzz never collides with a toast bubble
            self._spawn_accum_s += dt
            if self._spawn_accum_s >= 0.95:
                self._spawn_accum_s = 0.0
                self._particles.append(
                    FloatingParticle(
                        x=122.0,
                        y=118.0,
                        vx=22.0,
                        vy=-18.0,
                        age=0.0,
                        lifetime=1.6,
                        kind="zzz",
                        text="z",
                        size=10.0,
                    )
                )
        else:
            self._spawn_accum_s = 0.45

        alive: list[FloatingParticle] = []
        for p in self._particles:
            p.age += dt
            if p.age < p.lifetime:
                p.x += p.vx * dt + math.sin(p.age * 4.0) * 6.0 * dt
                p.y += p.vy * dt
                alive.append(p)
        self._particles = alive

        if not self._particles:
            if self.isVisible():
                self.hide()
            return

        anchor_y = pet_top_y - 42 if state == "sleep" else pet_top_y - 76
        self.move(int(round(pet_center_x - self.width() / 2.0)), int(round(anchor_y)))
        if not self.isVisible():
            self.show()
            apply_overlay_styles(int(self.winId()), click_through=True)
        self.update()

    def ensure_zorder(self) -> None:
        if self.isVisible():
            ensure_topmost(int(self.winId()))

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        if not self._particles:
            return
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        for p in self._particles:
            t = p.age / p.lifetime
            alpha = min(1.0, t * 4.0) * max(0.0, 1.0 - max(0.0, (t - 0.55) / 0.45))
            painter.setOpacity(alpha)
            font = QtGui.QFont(self._font)
            scale = 0.85 + 0.55 * t
            font.setPointSizeF(p.size * scale)
            painter.setFont(font)

            label = "Z" if (p.kind == "zzz" and t > 0.45) else p.text
            # Crisp outline + glowing tint
            painter.setPen(QtGui.QColor(15, 23, 42, 210))
            painter.drawText(QtCore.QPointF(p.x + 1, p.y + 1), label)
            color = QtGui.QColor(147, 197, 253) if p.kind == "zzz" else QtGui.QColor(253, 224, 71)
            painter.setPen(color)
            painter.drawText(QtCore.QPointF(p.x, p.y), label)
