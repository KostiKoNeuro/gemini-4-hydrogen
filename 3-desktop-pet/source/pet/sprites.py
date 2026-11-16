"""Offline sprite loader, directional cache, and O(1) alpha hit-testing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6 import QtCore, QtGui

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
SPRITES_DIR = ASSETS_DIR / "sprites"

# Display logical size on 100% DPI desktop (canvas is 256x256 for crisp 2x HiDPI)
PET_LOGICAL_SIZE = 128

POSE_NAMES = (
    "idle",
    "idle_blink",
    "walk_1",
    "walk_2",
    "grabbed",
    "tossed",
    "sleep",
    "eat",
    "react_link",
    "react_code",
    "react_number",
    "react_longtext",
)


@dataclass
class SpriteFrame:
    pixmap_right: QtGui.QPixmap
    pixmap_left: QtGui.QPixmap
    image_right: QtGui.QImage
    image_left: QtGui.QImage


class SpriteBank:
    """Loads all offline PNG sprites and provides directional frames + alpha hit tests."""

    def __init__(self, sprites_dir: Path = SPRITES_DIR) -> None:
        self.frames: dict[str, SpriteFrame] = {}
        self.sprites_dir = sprites_dir
        self._load_all()

    def _load_all(self) -> None:
        for pose in POSE_NAMES:
            path = self.sprites_dir / f"{pose}.png"
            if not path.is_file():
                continue
            img_r = QtGui.QImage(str(path)).convertToFormat(QtGui.QImage.Format.Format_RGBA8888)
            img_l = img_r.flipped(QtCore.Qt.Orientation.Horizontal)
            pm_r = QtGui.QPixmap.fromImage(img_r)
            pm_l = QtGui.QPixmap.fromImage(img_l)
            self.frames[pose] = SpriteFrame(
                pixmap_right=pm_r,
                pixmap_left=pm_l,
                image_right=img_r,
                image_left=img_l,
            )

        if "idle" not in self.frames:
            raise FileNotFoundError(
                f"Required base sprite missing at {self.sprites_dir / 'idle.png'}"
            )

    def get_pixmap(self, pose: str, facing_right: bool) -> QtGui.QPixmap:
        frame = self.frames.get(pose) or self.frames["idle"]
        return frame.pixmap_right if facing_right else frame.pixmap_left

    def hit_test_alpha(
        self,
        pose: str,
        facing_right: bool,
        local_x: float,
        local_y: float,
        widget_size: int = PET_LOGICAL_SIZE,
        alpha_threshold: int = 20,
    ) -> bool:
        """Return True if widget-local point (local_x, local_y) lands on an opaque sprite pixel."""
        if local_x < 0 or local_y < 0 or local_x >= widget_size or local_y >= widget_size:
            return False

        frame = self.frames.get(pose) or self.frames["idle"]
        img = frame.image_right if facing_right else frame.image_left
        ix = int(local_x * img.width() / widget_size)
        iy = int(local_y * img.height() / widget_size)
        if ix < 0 or iy < 0 or ix >= img.width() or iy >= img.height():
            return False

        # Small 3px forgiveness radius around opaque outline makes grabbing feel snappy
        for dy in (-2, 0, 2):
            sy = max(0, min(img.height() - 1, iy + dy))
            for dx in (-2, 0, 2):
                sx = max(0, min(img.width() - 1, ix + dx))
                if QtGui.qAlpha(img.pixel(sx, sy)) >= alpha_threshold:
                    return True
        return False

    def load_tray_icon(self) -> QtGui.QIcon:
        icon_path = ASSETS_DIR / "app_icon.png"
        if icon_path.is_file():
            return QtGui.QIcon(str(icon_path))
        return QtGui.QIcon(self.frames["idle"].pixmap_right)
