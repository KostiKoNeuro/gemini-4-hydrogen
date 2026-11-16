"""Windows 11 Win32 helpers for desktop pet overlay, taskbar geometry, idle time, and clipboard."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

from PySide6 import QtCore, QtGui

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

HWND_TOPMOST = ctypes.c_void_p(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3
WM_NCHITTEST = 0x0084
HTTRANSPARENT = -1
WM_CLIPBOARDUPDATE = 0x031D

ABM_GETTASKBARPOS = 0x00000005

# Configure Win32 prototypes safely for 64-bit Windows
LONG_PTR = ctypes.c_ssize_t

user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = LONG_PTR

user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, LONG_PTR]
user32.SetWindowLongPtrW.restype = LONG_PTR

user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_uint,
]
user32.SetWindowPos.restype = wintypes.BOOL

user32.AddClipboardFormatListener.argtypes = [wintypes.HWND]
user32.AddClipboardFormatListener.restype = wintypes.BOOL

user32.RemoveClipboardFormatListener.argtypes = [wintypes.HWND]
user32.RemoveClipboardFormatListener.restype = wintypes.BOOL

user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD

user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND

user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ScreenToClient.restype = wintypes.BOOL

kernel32.GetTickCount.argtypes = []
kernel32.GetTickCount.restype = wintypes.DWORD


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("dwTime", wintypes.DWORD),
    ]


user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
user32.GetLastInputInfo.restype = wintypes.BOOL


class APPBARDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uCallbackMessage", wintypes.UINT),
        ("uEdge", wintypes.UINT),
        ("rc", wintypes.RECT),
        ("lParam", ctypes.c_ssize_t),
    ]


shell32.SHAppBarMessage.argtypes = [wintypes.DWORD, ctypes.POINTER(APPBARDATA)]
shell32.SHAppBarMessage.restype = ctypes.c_size_t


@dataclass(frozen=True)
class MonitorWalkSurface:
    left: int
    top: int
    right: int
    floor_y: int  # Exact top edge of the taskbar (or bottom of work area)


def apply_overlay_styles(hwnd: int, click_through: bool = False) -> None:
    """Apply WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST (and optional WS_EX_TRANSPARENT)."""
    if not hwnd:
        return
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    ex |= WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE
    if click_through:
        ex |= WS_EX_TRANSPARENT
    else:
        ex &= ~WS_EX_TRANSPARENT
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex)
    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


def set_click_through(hwnd: int, click_through: bool) -> None:
    """Toggle WS_EX_TRANSPARENT on an already-configured overlay window."""
    if not hwnd:
        return
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    desired = (ex | WS_EX_TRANSPARENT) if click_through else (ex & ~WS_EX_TRANSPARENT)
    if desired != ex:
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, desired)


def ensure_topmost(hwnd: int) -> None:
    """Re-assert HWND_TOPMOST without activating or stealing focus."""
    if not hwnd:
        return
    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
    )


def register_clipboard_listener(hwnd: int) -> bool:
    return bool(hwnd and user32.AddClipboardFormatListener(hwnd))


def unregister_clipboard_listener(hwnd: int) -> None:
    if hwnd:
        user32.RemoveClipboardFormatListener(hwnd)


def get_clipboard_sequence() -> int:
    return int(user32.GetClipboardSequenceNumber())


def get_system_idle_ms() -> int:
    """Milliseconds since last keyboard/mouse input anywhere in the Windows session."""
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0
    now_ticks = int(kernel32.GetTickCount())
    return (now_ticks - int(lii.dwTime)) & 0xFFFFFFFF


def get_cursor_logical_pos() -> QtCore.QPoint:
    """Global cursor position in Qt logical coordinates."""
    return QtGui.QCursor.pos()


def get_foreground_hwnd() -> int:
    return int(user32.GetForegroundWindow() or 0)


def get_taskbar_rect_physical() -> tuple[int, QtCore.QRect | None]:
    """Query Windows taskbar edge and physical rect via SHAppBarMessage."""
    abd = APPBARDATA()
    abd.cbSize = ctypes.sizeof(APPBARDATA)
    ok = shell32.SHAppBarMessage(ABM_GETTASKBARPOS, ctypes.byref(abd))
    if not ok:
        return 3, None
    rc = abd.rc
    if rc.right <= rc.left or rc.bottom <= rc.top:
        return int(abd.uEdge), None
    return int(abd.uEdge), QtCore.QRect(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)


def get_surface_for_point(x: float, y: float) -> MonitorWalkSurface:
    """Return walk bounds and taskbar floor_y (in Qt logical coords) for the screen at (x, y)."""
    screens = QtGui.QGuiApplication.screens()
    if not screens:
        return MonitorWalkSurface(0, 0, 1920, 1032)

    pt = QtCore.QPoint(int(round(x)), int(round(y)))
    screen = QtGui.QGuiApplication.screenAt(pt) or QtGui.QGuiApplication.primaryScreen()
    if screen is None:
        screen = screens[0]

    full = screen.geometry()
    avail = screen.availableGeometry()
    # Exclusive right/bottom edges in Qt logical coords
    left = avail.left()
    top = full.top()
    right = avail.left() + avail.width()
    floor_y = avail.top() + avail.height()

    # Check primary taskbar via SHAppBarMessage if available and on this screen
    if screen == QtGui.QGuiApplication.primaryScreen():
        edge, tb_phys = get_taskbar_rect_physical()
        if tb_phys is not None and edge == 3:  # ABE_BOTTOM
            dpr = max(1.0, float(screen.devicePixelRatio()))
            tb_logical_top = int(round(tb_phys.top() / dpr))
            if full.top() < tb_logical_top <= full.top() + full.height():
                floor_y = min(floor_y, tb_logical_top) if floor_y == full.top() + full.height() else tb_logical_top

    return MonitorWalkSurface(left=left, top=top, right=right, floor_y=floor_y)


def get_virtual_bounds() -> QtCore.QRect:
    """Bounding rect spanning all active monitors in Qt logical coordinates."""
    screens = QtGui.QGuiApplication.screens()
    if not screens:
        return QtCore.QRect(0, 0, 1920, 1080)
    rect = QtCore.QRect()
    for s in screens:
        rect = rect.united(s.geometry())
    return rect
