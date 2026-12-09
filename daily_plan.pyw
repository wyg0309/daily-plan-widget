# -*- coding: utf-8 -*-
"""每日计划 · Windows 桌面小挂件

v1.2.0
  · 背景透明度：只调卡片底色（按桌面取色混合），文字始终不透明
  · 圆角窗口：卡片四角真正镂空，不再是方块
  · 收起样式三选一：竖条 / 方卡 / 横条
  · 新的简约图标

v1.1.0
  · 设置面板：背景颜色、透明度、置顶
  · 输入框提示改为浮层
  · 计划可反复编辑、拖动排序
  · 关闭入口移出右上角
"""

from __future__ import annotations

import ctypes
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import uuid
import tkinter as tk
from tkinter import colorchooser, font as tkfont
from tkinter import messagebox

VERSION = "1.4.0"
APP_NAME = "每日计划"
MUTEX_NAME = "Local\\DailyPlanWidget.v1"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
HINT = "添加今天的计划，按回车保存"
FONT_UI = "Microsoft YaHei UI"

KEY_COLOR = "#fe01fe"            # 透明色键：这个颜色的像素会被 Windows 镂空
CARD_RADIUS = 14                 # 逻辑像素
PAD = 10                         # 内容相对卡片边缘的内缩

PRESETS = [
    ("白", "#ffffff"),
    ("米黄", "#fbf4e4"),
    ("浅灰", "#f1f2f4"),
    ("浅蓝", "#e9f1fb"),
    ("浅绿", "#e9f4ec"),
    ("深灰", "#2b2d31"),
    ("墨黑", "#141517"),
]

PILL_SIZE = (70, 70)             # 收起后的小方卡尺寸

MIN_W, MIN_H = 250, 210
MIN_ALPHA, MAX_ALPHA = 0.30, 1.0


# --------------------------------------------------------------------------
# 颜色工具
# --------------------------------------------------------------------------
def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def rgb_to_hex(rgb) -> str:
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return "#%02x%02x%02x" % (r, g, b)


def mix(color_a: str, color_b: str, ratio: float) -> str:
    ra, ga, ba = hex_to_rgb(color_a)
    rb, gb, bb = hex_to_rgb(color_b)
    return rgb_to_hex((ra + (rb - ra) * ratio, ga + (gb - ga) * ratio, ba + (bb - ba) * ratio))


def luminance(color: str) -> float:
    r, g, b = (c / 255.0 for c in hex_to_rgb(color))

    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def is_hex_color(value) -> bool:
    if not isinstance(value, str):
        return False
    value = value.strip()
    if not value.startswith("#") or len(value) not in (4, 7):
        return False
    try:
        hex_to_rgb(value)
        return True
    except Exception:
        return False


class Theme:
    """由卡片底色推导整套配色；深色底自动换浅色字。"""

    def __init__(self, bg: str):
        self.bg = bg if is_hex_color(bg) else "#ffffff"
        self.dark = luminance(self.bg) < 0.42
        fg = "#f2f3f6" if self.dark else "#1f2328"
        self.fg = fg
        self.sub = mix(self.bg, fg, 0.46)
        self.done = mix(self.bg, fg, 0.36)
        self.line = mix(self.bg, fg, 0.12)
        self.hover = mix(self.bg, fg, 0.065)
        self.field = mix(self.bg, fg, 0.055)
        self.check_border = mix(self.bg, fg, 0.32)
        self.accent = "#9a92ff" if self.dark else "#4f46e5"
        self.accent_fill = "#6f66f0" if self.dark else "#4f46e5"
        self.soft = mix(self.bg, self.accent, 0.16 if self.dark else 0.10)
        self.danger = "#ff7a7a" if self.dark else "#e5484d"
        self.on_accent = "#ffffff"


# --------------------------------------------------------------------------
# 平台相关
# --------------------------------------------------------------------------
def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def virtual_screen() -> tuple[int, int, int, int]:
    u = ctypes.windll.user32
    return (u.GetSystemMetrics(76), u.GetSystemMetrics(77),
            u.GetSystemMetrics(78), u.GetSystemMetrics(79))


def desktop_average(x: int, y: int, w: int, h: int) -> str | None:
    """取窗口四周（外侧 6px）桌面的平均色，用来模拟「背景半透明」。

    文字保持不透明，所以不能用整窗 alpha；这里改成把卡片底色和桌面颜色混合。
    """
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        user32.GetDC.argtypes = [ctypes.c_void_p]
        user32.GetDC.restype = ctypes.c_void_p
        user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi32.GetPixel.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        gdi32.GetPixel.restype = ctypes.c_uint

        hdc = user32.GetDC(None)
        if not hdc:
            return None
        try:
            vx, vy, vw, vh = virtual_screen()
            points = []
            for fx in (0.15, 0.5, 0.85):
                points.append((x + w * fx, y - 6))
                points.append((x + w * fx, y + h + 6))
            for fy in (0.15, 0.5, 0.85):
                points.append((x - 6, y + h * fy))
                points.append((x + w + 6, y + h * fy))

            total = [0, 0, 0]
            count = 0
            for px, py in points:
                xi = int(max(vx, min(px, vx + vw - 1)))
                yi = int(max(vy, min(py, vy + vh - 1)))
                color = gdi32.GetPixel(hdc, xi, yi)
                if color == 0xFFFFFFFF:
                    continue
                total[0] += color & 0xFF
                total[1] += (color >> 8) & 0xFF
                total[2] += (color >> 16) & 0xFF
                count += 1
        finally:
            user32.ReleaseDC(None, hdc)
        if not count:
            return None
        return rgb_to_hex([c / count for c in total])
    except Exception:
        return None


def app_dir() -> str:
    """找一个真的能写入的数据目录（权限异常时自动换下一个）。"""
    global _APP_DIR_CACHE
    if _APP_DIR_CACHE:
        return _APP_DIR_CACHE

    candidates = []
    roaming = os.environ.get("APPDATA")
    if roaming:
        candidates.append(os.path.join(roaming, "DailyPlan"))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(os.path.join(local, "DailyPlan"))
    try:
        candidates.append(os.path.join(
            os.path.dirname(os.path.abspath(sys.executable)), "DailyPlan-data"))
    except Exception:
        pass
    candidates.append(os.path.join(os.path.expanduser("~"), "DailyPlan"))

    for path in candidates:
        try:
            os.makedirs(path, exist_ok=True)
            probe = os.path.join(path, ".write-probe")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("1")
            os.remove(probe)
            _APP_DIR_CACHE = path
            return path
        except Exception:
            continue

    _APP_DIR_CACHE = candidates[0]
    return candidates[0]


_APP_DIR_CACHE: str | None = None


def log(message: str) -> None:
    try:
        with open(os.path.join(app_dir(), "app.log"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message))
    except Exception as error:
        try:
            print("[log] failed: %r" % (error,), flush=True)
        except Exception:
            pass


def data_path() -> str:
    return os.path.join(app_dir(), "plan.json")


def claim_single_instance() -> bool:
    """已有实例时把它叫到前面并返回 False；否则返回 True。"""
    try:
        global _MUTEX_HANDLE
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        _MUTEX_HANDLE = handle or None
        already = (handle == 0) or (kernel32.GetLastError() == 183)
        if not already:
            return True
        hwnd = user32.FindWindowW(None, APP_NAME)
        if not hwnd:
            log("mutex exists but no window found; starting anyway")
            return True
        user32.ShowWindow(hwnd, 9)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        log("existing window raised; exiting")
        return False
    except Exception:
        log("single instance check failed:\n" + __import__("traceback").format_exc())
        return True


def today_key() -> str:
    return datetime.date.today().isoformat()


# --------------------------------------------------------------------------
# 检查更新（只下载 exe 本体，约 2MB）
# --------------------------------------------------------------------------
UPDATE_REPO = "wyg0309/daily-plan-widget"
UPDATE_API = "https://api.github.com/repos/%s/releases/latest" % UPDATE_REPO
UPDATE_PAGE = "https://github.com/%s/releases/latest" % UPDATE_REPO
UPDATE_UA = "daily-plan-widget-updater"

_MUTEX_HANDLE = None


def release_single_instance() -> None:
    """更新前主动释放互斥体，否则新进程会以为已有实例在跑而直接退出。"""
    global _MUTEX_HANDLE
    if _MUTEX_HANDLE:
        try:
            ctypes.windll.kernel32.CloseHandle(_MUTEX_HANDLE)
        except Exception:
            pass
        _MUTEX_HANDLE = None


def version_tuple(text) -> tuple:
    parts = re.findall(r"\d+", str(text))
    if not parts:
        return (0,)
    return tuple(int(p) for p in parts[:3])


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def fetch_latest_release(timeout: int = 10) -> dict:
    """读 GitHub 上最新 Release，返回 {"version","exe_url","page"}。"""
    url = os.environ.get("DAILYPLAN_UPDATE_URL") or UPDATE_API
    request = urllib.request.Request(url, headers={
        "User-Agent": UPDATE_UA,
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8-sig"))

    tag = data.get("tag_name") or data.get("tag") or ""
    exe_url = ""
    for asset in data.get("assets") or []:
        name = str(asset.get("name", ""))
        if name.lower().endswith(".exe"):
            exe_url = asset.get("browser_download_url") or asset.get("url") or ""
            break
    return {
        "version": str(tag).lstrip("vV"),
        "exe_url": exe_url,
        "page": data.get("html_url") or UPDATE_PAGE,
    }


def download_file(url: str, dest: str, timeout: int = 120) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": UPDATE_UA})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        with open(dest, "wb") as f:
            shutil.copyfileobj(response, f)
    return dest


def swap_running_exe(new_exe: str) -> str:
    """把正在运行的 exe 换成新版本。

    Windows 不允许覆盖运行中的 exe，但允许重命名——所以先把旧的改名，
    再把新文件放到原位；失败就回滚，保证不会两头空。
    """
    exe = sys.executable
    old = exe + ".old"
    try:
        if os.path.exists(old):
            os.remove(old)
    except OSError:
        pass
    os.rename(exe, old)
    try:
        os.replace(new_exe, exe)
    except Exception:
        try:
            os.rename(old, exe)
        except Exception:
            pass
        raise
    return exe


def cleanup_update_leftovers() -> None:
    """启动时清掉上次更新留下的 .old / .part 文件。"""
    if not is_frozen():
        return
    try:
        folder = os.path.dirname(sys.executable)
        for name in os.listdir(folder):
            if name.endswith(".exe.old") or name.endswith(".exe.part") \
                    or name.endswith(".update.exe"):
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass
    except Exception:
        pass


# --------------------------------------------------------------------------
# 存档
# --------------------------------------------------------------------------
class Store:
    def __init__(self) -> None:
        self.path = data_path()
        self.days: dict[str, list[dict]] = {}
        self.window: dict = {}
        self.ui: dict = {
            "bg": "#ffffff",
            "alpha": 1.0,
            "collapsed": False,
            "topmost": True,
            "dock": "right",
            "pill_y": None,
            "auto_check": False,
        }
        self._load()

    def _load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            return
        except Exception:
            try:
                os.replace(self.path, self.path + ".bak")
            except Exception:
                pass
            return
        if not isinstance(raw, dict):
            return

        days = raw.get("days")
        if isinstance(days, dict):
            for key, value in days.items():
                if isinstance(value, list):
                    self.days[key] = [t for t in value if isinstance(t, dict) and "text" in t]

        window = raw.get("window")
        if isinstance(window, dict):
            self.window = window
            for key in ("collapsed", "topmost"):
                if key in window:
                    self.ui[key] = bool(window[key])
        ui = raw.get("ui")
        if isinstance(ui, dict):
            self.ui.update({k: v for k, v in ui.items() if k in self.ui})
        if not is_hex_color(str(self.ui.get("bg"))) or str(self.ui.get("bg")).lower() == KEY_COLOR:
            self.ui["bg"] = "#ffffff"
        try:
            self.ui["alpha"] = max(MIN_ALPHA, min(MAX_ALPHA, float(self.ui.get("alpha", 1.0))))
        except Exception:
            self.ui["alpha"] = 1.0

    def save(self) -> None:
        payload = {
            "version": 3,
            "days": self.days,
            "window": {k: v for k, v in self.window.items() if k in ("x", "y", "w", "h")},
            "ui": self.ui,
        }
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except Exception:
            pass

    # -- 任务 -----------------------------------------------------------
    def tasks(self, day: str) -> list[dict]:
        return self.days.get(day, [])

    def add(self, day: str, text: str) -> dict:
        task = {"id": uuid.uuid4().hex[:12], "text": text, "done": False}
        self.days.setdefault(day, []).append(task)
        return task

    def toggle(self, day: str, task_id: str) -> None:
        for task in self.days.get(day, []):
            if task.get("id") == task_id:
                task["done"] = not task.get("done")
                return

    def delete(self, day: str, task_id: str) -> None:
        self.days[day] = [t for t in self.days.get(day, []) if t.get("id") != task_id]

    def rename(self, day: str, task_id: str, text: str) -> None:
        for task in self.days.get(day, []):
            if task.get("id") == task_id:
                task["text"] = text
                return

    def move(self, day: str, source: int, target: int) -> None:
        tasks = self.days.get(day)
        if not tasks or source < 0 or source >= len(tasks):
            return
        task = tasks.pop(source)
        if target > source:
            target -= 1
        target = max(0, min(target, len(tasks)))
        tasks.insert(target, task)

    def clear_done(self, day: str) -> None:
        self.days[day] = [t for t in self.days.get(day, []) if not t.get("done")]

    def unfinished_before(self, day: str) -> tuple[str, list[dict]]:
        keys = sorted(k for k in self.days if k < day)
        for key in reversed(keys):
            left = [t for t in self.days[key] if not t.get("done")]
            if left:
                return key, left
        return "", []


class TaskRow:
    __slots__ = ("task", "frame", "box", "label", "close")

    def __init__(self, task, frame, box, label, close):
        self.task = task
        self.frame = frame
        self.box = box
        self.label = label
        self.close = close


class AlphaSlider(tk.Canvas):
    """自绘透明度滑杆（系统 Scale 在深色底上看不清）。"""

    def __init__(self, parent, theme, px, value, on_change, on_commit=None):
        super().__init__(parent, bg=theme.bg, height=px(24), highlightthickness=0, bd=0,
                         cursor="hand2")
        self.theme = theme
        self.px = px
        self.value = value
        self.on_change = on_change
        self.on_commit = on_commit
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._press)
        self.bind("<ButtonRelease-1>", self._release)

    def _release(self, _event) -> None:
        if self.on_commit:
            self.on_commit(self.value)

    def set(self, value: float) -> None:
        self.value = max(MIN_ALPHA, min(MAX_ALPHA, float(value)))
        self.draw()

    def _press(self, event) -> None:
        pad = self.px(9)
        span = max(1, self.winfo_width() - 2 * pad)
        ratio = max(0.0, min(1.0, (event.x - pad) / float(span)))
        self.value = MIN_ALPHA + (MAX_ALPHA - MIN_ALPHA) * ratio
        self.draw()
        self.on_change(self.value)

    def draw(self) -> None:
        self.delete("all")
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 4 or height <= 4:
            return
        pad = self.px(9)
        cy = height / 2.0
        thickness = self.px(4)
        self.create_line(pad, cy, width - pad, cy, width=thickness,
                         fill=self.theme.line, capstyle="round")
        ratio = (self.value - MIN_ALPHA) / (MAX_ALPHA - MIN_ALPHA)
        x = pad + (width - 2 * pad) * ratio
        if x > pad + 0.6:
            self.create_line(pad, cy, x, cy, width=thickness,
                             fill=self.theme.accent_fill, capstyle="round")
        radius = self.px(7)
        self.create_oval(x - radius, cy - radius, x + radius, cy + radius,
                         fill=self.theme.accent_fill, outline=self.theme.bg,
                         width=max(1, self.px(2)))


# --------------------------------------------------------------------------
# 圆角卡片绘制
# --------------------------------------------------------------------------
def rounded_points(x0, y0, x1, y1, radius, steps=8):
    """圆角矩形的采样点，供 canvas.create_polygon 使用。"""
    r = max(0.0, min(radius, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    if r <= 0.5:
        return [x0, y0, x1, y0, x1, y1, x0, y1]
    pts = []
    corners = [
        (x1 - r, y0 + r, -90, 0),
        (x1 - r, y1 - r, 0, 90),
        (x0 + r, y1 - r, 90, 180),
        (x0 + r, y0 + r, 180, 270),
    ]
    for cx, cy, start, end in corners:
        for i in range(steps + 1):
            angle = math.radians(start + (end - start) * i / steps)
            pts.extend((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return pts


def draw_card(canvas, x0, y0, x1, y1, radius, fill, outline=None, tag="card"):
    """在 canvas 上画一个圆角卡片（先多边形填充，再描边）。"""
    points = rounded_points(x0 + 0.5, y0 + 0.5, x1 - 0.5, y1 - 0.5, radius)
    canvas.create_polygon(points, fill=fill, outline="", tags=tag)
    if outline:
        canvas.create_polygon(points, fill="", outline=outline, width=1, tags=tag)


# --------------------------------------------------------------------------
# 主界面
# --------------------------------------------------------------------------
class DailyPlanApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.store = Store()
        self.day = today_key()
        self.collapsed = bool(self.store.ui.get("collapsed"))
        self.topmost = bool(self.store.ui.get("topmost", True))
        self.settings_open = False

        self._rows: list[TaskRow] = []
        self._press = None
        self._pending_click = None
        self._drag_state = None
        self._resize_state = None
        self._edit = None
        self._save_job = None
        self._render_job = None
        self._card_job = None
        self._last_width = 0
        self._indicator = None
        self._hover_row = None
        self._icon_redrawers = {}
        self._tip = None
        self._update_thread = None
        self._update_info = None
        self._update_error = ""
        self._update_state = "idle"

        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.sampled = None
        self.t = Theme(self._effective_bg())
        self._make_fonts()
        self._build_ui()
        self._apply_collapsed_view()
        self.root.attributes("-topmost", self.topmost)
        self.refresh()
        if float(self.store.ui.get("alpha", 1.0)) < 0.999:
            self.root.after(180, self._refresh_colors)

        self.root.bind("<Configure>", self._on_root_configure)
        self.root.bind_all("<MouseWheel>", self._on_wheel)
        self.root.after(18000, self._tick)
        if self.store.ui.get("auto_check"):
            self.root.after(3500, lambda: self.start_update_check(False))

    # -- 颜色 -----------------------------------------------------------
    def _effective_bg(self) -> str:
        """背景透明度：把底色和窗口四周的桌面颜色混合。文字永远不透明。"""
        base = self.store.ui["bg"]
        alpha = float(self.store.ui.get("alpha", 1.0))
        if alpha >= 0.999:
            return base
        try:
            w = self.root.winfo_width()
            h = self.root.winfo_height()
            x = self.root.winfo_x()
            y = self.root.winfo_y()
            if w > 20 and h > 20:
                sampled = desktop_average(x, y, w, h)
                if sampled:
                    self.sampled = sampled
                    return mix(base, sampled, 1.0 - alpha)
        except Exception:
            pass
        if self.sampled:
            return mix(base, self.sampled, 1.0 - alpha)
        return base

    def _refresh_colors(self) -> None:
        color = self._effective_bg()
        if color == self.t.bg:
            self._draw_background()
            return
        scroll = None
        if hasattr(self, "canvas") and not self.collapsed:
            try:
                scroll = self.canvas.yview()[0]
            except Exception:
                scroll = None
        was_settings = self.settings_open
        self.close_settings()
        self.t = Theme(color)
        for widget in self.root.winfo_children():
            widget.destroy()
        self._rows = []
        self._indicator = None
        self._build_ui()
        self.render()
        self._apply_collapsed_view()
        if scroll and hasattr(self, "canvas"):
            try:
                self.canvas.yview_moveto(scroll)
            except Exception:
                pass
        self._update_carry()
        self._draw_pill()
        if was_settings:
            self.open_settings()

    # -- 尺寸/字体 -------------------------------------------------------
    def px(self, value: float) -> int:
        return int(round(value * self.scale))

    def _make_fonts(self) -> None:
        p = self.px
        self.f_title = tkfont.Font(family=FONT_UI, size=-p(15), weight="bold")
        self.f_date = tkfont.Font(family=FONT_UI, size=-p(12))
        self.f_task = tkfont.Font(family=FONT_UI, size=-p(14))
        self.f_done = tkfont.Font(family=FONT_UI, size=-p(14), overstrike=1)
        self.f_small = tkfont.Font(family=FONT_UI, size=-p(12))
        self.f_tiny = tkfont.Font(family=FONT_UI, size=-p(11))
        self.f_btn = tkfont.Font(family=FONT_UI, size=-p(12))
        self.f_entry = tkfont.Font(family=FONT_UI, size=-p(13))
        self.f_pill = tkfont.Font(family=FONT_UI, size=-p(11))

    # -- 构建界面 --------------------------------------------------------
    def _build_ui(self) -> None:
        t = self.t
        root = self.root
        root.configure(bg=KEY_COLOR)
        root.overrideredirect(True)
        try:
            root.attributes("-transparentcolor", KEY_COLOR)
        except Exception:
            pass

        # 圆角卡片背景（整窗图层）
        self.bg_canvas = tk.Canvas(root, bg=KEY_COLOR, highlightthickness=0, bd=0)
        self.bg_canvas.pack(side="top", fill="both", expand=True)
        self.bg_canvas.bind("<Configure>", lambda e: self._schedule_card())
        self.bg_canvas.bind("<Button-1>", self._pill_press)
        self.bg_canvas.bind("<B1-Motion>", self._pill_motion)
        self.bg_canvas.bind("<ButtonRelease-1>", self._pill_release)
        self.bg_canvas.bind("<Button-3>", self._pill_menu)

        # 内容区（内缩 PAD，四角才不会盖住圆角）
        pad = self.px(PAD)
        self.shell = tk.Frame(root, bg=t.bg)
        self.shell.place(x=pad, y=pad, relwidth=1, relheight=1,
                         width=-2 * pad, height=-2 * pad)

        self.header = tk.Frame(self.shell, bg=t.bg)
        self.header.pack(side="top", fill="x")

        # 第一行：标题 + 图标按钮（同一行，自动垂直居中）
        head_row = tk.Frame(self.header, bg=t.bg)
        head_row.pack(side="top", fill="x", padx=(self.px(10), self.px(6)),
                      pady=(self.px(8), 0))
        self.title_lbl = tk.Label(head_row, text=APP_NAME, bg=t.bg, fg=t.fg,
                                  font=self.f_title, anchor="w")
        self.title_lbl.pack(side="left")

        self.btn_fold = self._icon_button(head_row, "collapse",
                                          lambda: self.set_collapsed(True), "收起")
        self.btn_pin = self._icon_button(head_row, "pin", self.toggle_topmost, "置顶")
        self.btn_settings = self._icon_button(head_row, "settings", self.open_settings, "设置")

        # 第二行：日期
        self.date_lbl = tk.Label(self.header, text="", bg=t.bg, fg=t.sub,
                                 font=self.f_date, anchor="w")
        self.date_lbl.pack(side="top", anchor="w", padx=self.px(10),
                           pady=(self.px(2), self.px(7)))

        for widget in (self.header, head_row, self.title_lbl, self.date_lbl):
            widget.bind("<Button-1>", self._drag_press)
            widget.bind("<B1-Motion>", self._drag_motion)
            widget.bind("<ButtonRelease-1>", self._drag_release)

        self.header_line = tk.Frame(self.shell, bg=t.line, height=1)
        self.header_line.pack(side="top", fill="x", padx=self.px(12))

        self.body = tk.Frame(self.shell, bg=t.bg)
        self.body.pack(side="top", fill="both", expand=True)

        # 进度
        self.prog_area = tk.Frame(self.body, bg=t.bg)
        self.prog_area.pack(side="top", fill="x", padx=self.px(14),
                            pady=(self.px(10), self.px(4)))
        self.prog_label = tk.Label(self.prog_area, text="今日进度", bg=t.bg, fg=t.sub,
                                   font=self.f_small, anchor="w")
        self.prog_label.pack(side="left")
        self.prog_count = tk.Label(self.prog_area, text="", bg=t.bg, fg=t.sub,
                                   font=self.f_small, anchor="e")
        self.prog_count.pack(side="right")

        self.prog_canvas = tk.Canvas(self.body, bg=t.bg, height=self.px(6),
                                     highlightthickness=0, bd=0)
        self.prog_canvas.pack(side="top", fill="x", padx=self.px(14))
        self.prog_canvas.bind("<Configure>", lambda e: self._draw_progress())

        # 更新提示条
        self.update_bar = tk.Frame(self.body, bg=t.soft)
        self.update_lbl = tk.Label(self.update_bar, text="", bg=t.soft, fg=t.accent,
                                   font=self.f_small, anchor="w")
        self.update_lbl.pack(side="left", padx=(self.px(10), self.px(4)), pady=self.px(5))
        self.update_go = tk.Label(self.update_bar, text="立即更新", bg=t.accent_fill,
                                  fg=t.on_accent, font=self.f_small, cursor="hand2",
                                  padx=self.px(8), pady=self.px(1))
        self.update_go.pack(side="right", padx=(0, self.px(8)), pady=self.px(4))
        self.update_go.bind("<Button-1>", lambda e: self.start_update())
        self.update_close = tk.Label(self.update_bar, text="\u2715", bg=t.soft, fg=t.sub,
                                     font=self.f_small, cursor="hand2")
        self.update_close.pack(side="right", padx=(0, self.px(6)))
        self.update_close.bind("<Button-1>", lambda e: self.dismiss_update())

        # 底部输入框（先于列表 pack，窗口变小时列表先收缩）
        self.footer = tk.Frame(self.body, bg=t.bg)
        self.footer.pack(side="bottom", fill="x", padx=(self.px(12), self.px(20)),
                         pady=self.px(10))

        self.field = tk.Frame(self.footer, bg=t.field)
        self.field.pack(side="left", fill="x", expand=True)
        self.field.bind("<Configure>", lambda e: self._sync_hint())

        self.entry = tk.Entry(self.field, bg=t.field, fg=t.fg, font=self.f_entry,
                              bd=0, relief="flat", highlightthickness=0,
                              insertbackground=t.fg)
        self.entry.pack(side="left", fill="x", expand=True,
                        padx=(self.px(10), 0), pady=self.px(6))
        self.entry.bind("<Return>", lambda e: self.add_from_entry())
        self.entry.bind("<Escape>", lambda e: self.root.focus_set())
        self.entry.bind("<FocusIn>", lambda e: self._sync_hint())
        self.entry.bind("<FocusOut>", lambda e: self._sync_hint())
        self.entry.bind("<KeyRelease>", lambda e: self._sync_hint())

        self.add_btn = tk.Label(self.field, text="\uff0b", bg=t.field, fg=t.accent,
                                font=self.f_entry, cursor="hand2", padx=self.px(8))
        self.add_btn.pack(side="right", fill="y")
        self.add_btn.bind("<Button-1>", lambda e: self.add_from_entry())

        self.hint = tk.Label(self.field, text=HINT, bg=t.field, fg=t.sub, font=self.f_entry)
        self.hint.place(x=self.px(11), rely=0.5, anchor="w")
        self.hint.bind("<Button-1>", lambda e: self.entry.focus_set())

        # 顺延提示
        self.carry_bar = tk.Frame(self.body, bg=t.soft)
        self.carry_lbl = tk.Label(self.carry_bar, text="", bg=t.soft, fg=t.accent,
                                  font=self.f_small, anchor="w")
        self.carry_lbl.pack(side="left", padx=(self.px(10), self.px(4)), pady=self.px(5))
        self.carry_dismiss = tk.Label(self.carry_bar, text="\u2715", bg=t.soft, fg=t.sub,
                                      font=self.f_small, cursor="hand2")
        self.carry_dismiss.pack(side="right", padx=(0, self.px(9)))
        self.carry_btn = tk.Label(self.carry_bar, text="一键顺延", bg=t.accent_fill,
                                  fg=t.on_accent, font=self.f_small, cursor="hand2",
                                  padx=self.px(8), pady=self.px(1))
        self.carry_btn.pack(side="right", padx=(0, self.px(8)), pady=self.px(4))
        self.carry_btn.bind("<Button-1>", lambda e: self.carry_over())
        self.carry_dismiss.bind("<Button-1>", lambda e: self.dismiss_carry())

        # 列表
        self.list_wrap = tk.Frame(self.body, bg=t.bg)
        self.list_wrap.pack(side="top", fill="both", expand=True, pady=(self.px(4), 0))
        self.canvas = tk.Canvas(self.list_wrap, bg=t.bg, highlightthickness=0, bd=0,
                                yscrollincrement=self.px(24))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Button-3>", self._list_menu)
        self.inner = tk.Frame(self.canvas, bg=t.bg)
        self._inner_window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner_configure)

        # 缩放手柄
        # 缩放手柄（放在右下角留白处，不压住输入框）
        size = self.px(14)
        self.grip = tk.Canvas(self.shell, width=size, height=size, bg=t.bg,
                              highlightthickness=0, bd=0, cursor="size_nw_se")
        tick = max(1, self.px(1.2))
        self.grip.create_line(size * 0.86, size * 0.34, size * 0.34, size * 0.86,
                              fill=t.line, width=tick, capstyle="round")
        self.grip.create_line(size * 0.86, size * 0.62, size * 0.62, size * 0.86,
                              fill=t.line, width=tick, capstyle="round")
        self.grip.bind("<Button-1>", self._resize_press)
        self.grip.bind("<B1-Motion>", self._resize_motion)
        self.grip.bind("<ButtonRelease-1>", self._resize_release)

        self.header.bind("<Button-3>", self._list_menu)
        self._draw_background()

    def _icon_button(self, parent: tk.Frame, kind: str, command, tip: str) -> tk.Canvas:
        """同一套线条风格的图标按钮（设置 / 置顶 / 收起）。"""
        t = self.t
        size = self.px(22)
        canvas = tk.Canvas(parent, width=size, height=size, bg=t.bg, highlightthickness=0,
                           bd=0, cursor="hand2")
        canvas.pack(side="right", padx=(self.px(7), 0))
        state = {"hover": False}

        def redraw():
            canvas.delete("all")
            color = t.sub
            if kind == "pin" and self.topmost:
                color = t.accent
            elif state["hover"]:
                color = t.fg
            self._draw_icon(canvas, kind, color, size)

        def enter(_e=None):
            state["hover"] = True
            redraw()
            self._show_tip(canvas, tip)

        def leave(_e=None):
            state["hover"] = False
            redraw()
            self._hide_tip()

        canvas.bind("<Button-1>", lambda e: (self._hide_tip(), command()))
        canvas.bind("<Enter>", enter)
        canvas.bind("<Leave>", leave)
        self._icon_redrawers[kind] = redraw
        redraw()
        return canvas

    def _draw_icon(self, canvas: tk.Canvas, kind: str, color: str, size: int) -> None:
        width = max(1, self.px(1.5))
        s = float(size)
        if kind == "settings":
            for index, offset in enumerate((0.32, 0.68, 0.44)):
                y = s * (0.30 + index * 0.20)
                canvas.create_line(s * 0.18, y, s * 0.82, y, fill=color,
                                   width=width, capstyle="round")
                x = s * (0.25 + offset * 0.5)
                radius = s * 0.085
                canvas.create_oval(x - radius, y - radius, x + radius, y + radius,
                                   fill=self.t.bg, outline=color, width=width)
        elif kind == "pin":
            canvas.create_line(s * 0.24, s * 0.24, s * 0.76, s * 0.24,
                               fill=color, width=width, capstyle="round")
            canvas.create_line(s * 0.50, s * 0.80, s * 0.50, s * 0.40,
                               fill=color, width=width, capstyle="round")
            canvas.create_line(s * 0.34, s * 0.55, s * 0.50, s * 0.38, s * 0.66, s * 0.55,
                               fill=color, width=width, capstyle="round", joinstyle="round")
        else:
            canvas.create_line(s * 0.28, s * 0.62, s * 0.50, s * 0.40, s * 0.72, s * 0.62,
                               fill=color, width=width, capstyle="round", joinstyle="round")

    def _show_tip(self, widget, text: str) -> None:
        self._hide_tip()
        if not text:
            return
        try:
            x = widget.winfo_rootx() + widget.winfo_width() // 2
            y = widget.winfo_rooty() + widget.winfo_height() + self.px(5)
            tip = tk.Toplevel(self.root)
            tip.overrideredirect(True)
            tip.configure(bg=self.t.line)
            tk.Label(tip, text=text, bg=self.t.line, fg=self.t.fg, font=self.f_tiny,
                     padx=self.px(7), pady=self.px(2)).pack()
            tip.update_idletasks()
            tip.geometry("+%d+%d" % (int(x - tip.winfo_width() / 2), int(y)))
            self._tip = tip
        except Exception:
            self._tip = None

    def _hide_tip(self) -> None:
        tip = getattr(self, "_tip", None)
        if tip is not None:
            try:
                tip.destroy()
            except Exception:
                pass
            self._tip = None

    # -- 卡片背景 --------------------------------------------------------
    def _schedule_card(self) -> None:
        if self._card_job:
            try:
                self.root.after_cancel(self._card_job)
            except Exception:
                pass
        self._card_job = self.root.after(30, self._draw_background)

    def _draw_background(self) -> None:
        self._card_job = None
        if not hasattr(self, "bg_canvas") or not self.bg_canvas.winfo_exists():
            return
        t = self.t
        canvas = self.bg_canvas
        canvas.delete("all")
        if self.collapsed:
            # 用目标尺寸画，别用 canvas 当前尺寸（窗口刚缩小时它还没更新）
            width, height = self._pill_size()
            self._draw_pill(width, height)
            return
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 4 or height <= 4:
            width = self.root.winfo_width()
            height = self.root.winfo_height()
        if width <= 4 or height <= 4:
            return
        draw_card(canvas, 0, 0, width, height, self.px(CARD_RADIUS), t.bg, t.line)

    # -- 收起卡片 --------------------------------------------------------
    def _pill_size(self) -> tuple[int, int]:
        return self.px(PILL_SIZE[0]), self.px(PILL_SIZE[1])

    def _draw_pill(self, width: int | None = None, height: int | None = None) -> None:
        if not self.collapsed or not hasattr(self, "bg_canvas"):
            return
        canvas = self.bg_canvas
        if not canvas.winfo_exists():
            return
        t = self.t
        width = width or canvas.winfo_width()
        height = height or canvas.winfo_height()
        if width <= 4 or height <= 4:
            return
        canvas.delete("all")

        tasks = self.store.tasks(self.day)
        total = len(tasks)
        done = sum(1 for x in tasks if x.get("done"))
        ratio = (done / total) if total else 0.0
        text_progress = ("%d/%d" % (done, total)) if total else "—"

        draw_card(canvas, 0, 0, width, height, self.px(16), t.bg, t.line)

        cx = width / 2.0
        # 方卡：大字进度 + 「今日」+ 底部细进度条
        canvas.create_text(cx, height * 0.42, text=text_progress, fill=t.fg,
                           font=self.f_title)
        canvas.create_text(cx, height * 0.66, text="今日", fill=t.sub, font=self.f_tiny)
        pad = self.px(12)
        y = height - self.px(11)
        canvas.create_line(pad, y, width - pad, y, width=max(1, self.px(2)),
                           fill=t.line, capstyle="round")
        if ratio > 0:
            canvas.create_line(pad, y, pad + (width - 2 * pad) * ratio, y,
                               width=max(1, self.px(2)), fill=t.accent_fill,
                               capstyle="round")

    def _pill_press(self, event) -> None:
        if not self.collapsed:
            return
        self._drag_state = [event.x_root, event.y_root, self.root.winfo_x(),
                            self.root.winfo_y(), False]

    def _pill_motion(self, event) -> None:
        if not self.collapsed or not self._drag_state:
            return
        sx, sy, wx, wy, moved = self._drag_state
        if abs(event.x_root - sx) > 3 or abs(event.y_root - sy) > 3:
            moved = True
        self.root.geometry("+%d+%d" % (wx, wy + (event.y_root - sy)))
        self._drag_state[4] = moved

    def _pill_release(self, _event) -> None:
        if not self.collapsed:
            return
        state, self._drag_state = self._drag_state, None
        if not state:
            return
        if state[4]:
            self.store.ui["pill_y"] = self.root.winfo_y()
            self._schedule_save()
        else:
            self.set_collapsed(False)

    def _pill_menu(self, event) -> None:
        if not self.collapsed:
            self._list_menu(event)
            return
        t = self.t
        menu = tk.Menu(self.root, tearoff=0, bg=t.bg, fg=t.fg,
                       activebackground=t.accent_fill, activeforeground=t.on_accent, bd=0)
        menu.add_command(label="展开", command=lambda: self.set_collapsed(False))
        menu.add_command(label="设置…",
                         command=lambda: (self.set_collapsed(False), self.open_settings()))
        menu.add_separator()
        menu.add_command(label="退出", command=self.close)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # -- 几何 -----------------------------------------------------------
    def _apply_collapsed_view(self) -> None:
        if self.collapsed:
            for widget in (self.header, self.header_line, self.body):
                widget.pack_forget()
            self.grip.place_forget()
            self.shell.place_forget()
            self._size_pill()
            # 先让窗口尺寸真正生效，否则会拿旧尺寸画卡片
            self.root.update_idletasks()
            self._draw_background()
        else:
            pad = self.px(PAD)
            self.shell.place(x=pad, y=pad, relwidth=1, relheight=1,
                             width=-2 * pad, height=-2 * pad)
            self.header.pack(side="top", fill="x")
            self.header_line.pack(side="top", fill="x", padx=self.px(12))
            self.body.pack(side="top", fill="both", expand=True)
            self.grip.place(relx=1.0, rely=1.0, anchor="se",
                            x=-self.px(2), y=-self.px(2))
            self._restore_geometry()
            self.root.update_idletasks()
            self._draw_background()

    def _restore_geometry(self) -> None:
        vx, vy, vw, vh = virtual_screen()
        w = max(self.px(MIN_W), int(self.store.window.get("w") or self.px(320)))
        h = max(self.px(MIN_H), int(self.store.window.get("h") or self.px(470)))
        x = self.store.window.get("x")
        y = self.store.window.get("y")
        if x is None or y is None or not (vx - 40 < x < vx + vw - 80 and vy - 20 < y < vy + vh - 60):
            x = vx + vw - w - self.px(56)
            y = vy + self.px(96)
        self.root.geometry("%dx%d+%d+%d" % (w, h, int(x), int(y)))
        self.root.update_idletasks()

    def _size_pill(self) -> None:
        vx, vy, vw, vh = virtual_screen()
        w, h = self._pill_size()
        dock = self.store.ui.get("dock") or "right"
        y = self.store.ui.get("pill_y")
        if y is None:
            y = vy + vh // 3
        y = max(vy + self.px(16), min(int(y), vy + vh - h - self.px(48)))
        x = vx if dock == "left" else vx + vw - w
        self.root.geometry("%dx%d+%d+%d" % (w, h, int(x), int(y)))
        self.root.update_idletasks()

    def _remember_geometry(self) -> None:
        if self.collapsed:
            return
        self.store.window.update({
            "x": self.root.winfo_x(),
            "y": self.root.winfo_y(),
            "w": self.root.winfo_width(),
            "h": self.root.winfo_height(),
        })
        self._schedule_save()

    def _on_root_configure(self, event) -> None:
        if event.widget is not self.root:
            return
        self._schedule_card()
        if not self.collapsed:
            self._remember_geometry()

    def _schedule_save(self) -> None:
        if self._save_job:
            try:
                self.root.after_cancel(self._save_job)
            except Exception:
                pass
        self._save_job = self.root.after(500, self._do_save)

    def _do_save(self) -> None:
        self._save_job = None
        self.store.save()

    # -- 拖动窗口 / 缩放 -------------------------------------------------
    def _drag_press(self, event) -> None:
        self._drag_state = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _drag_motion(self, event) -> None:
        if not self._drag_state:
            return
        sx, sy, wx, wy = self._drag_state
        self.root.geometry("+%d+%d" % (wx + (event.x_root - sx), wy + (event.y_root - sy)))

    def _drag_release(self, _event) -> None:
        if self._drag_state:
            self._drag_state = None
            self._remember_geometry()
            self._refresh_colors()

    def _resize_press(self, event) -> None:
        self._resize_state = (event.x_root, event.y_root,
                              self.root.winfo_width(), self.root.winfo_height())

    def _resize_motion(self, event) -> None:
        if not self._resize_state:
            return
        sx, sy, sw, sh = self._resize_state
        w = max(self.px(MIN_W), sw + (event.x_root - sx))
        h = max(self.px(MIN_H), sh + (event.y_root - sy))
        self.root.geometry("%dx%d" % (w, h))

    def _resize_release(self, _event) -> None:
        if self._resize_state:
            self._resize_state = None
            self._remember_geometry()
            self.render()
            self._refresh_colors()

    # -- 收起 / 展开 -----------------------------------------------------
    def set_collapsed(self, value: bool, remember: bool = True) -> None:
        value = bool(value)
        if value == self.collapsed:
            self._apply_collapsed_view()
            return
        if value and remember:
            self._remember_geometry()
            vx, vy, vw, vh = virtual_screen()
            center = self.root.winfo_x() + self.root.winfo_width() / 2.0
            self.store.ui["dock"] = "left" if center < vx + vw / 2.0 else "right"
            self.store.ui["pill_y"] = self.root.winfo_y()
        self.collapsed = value
        self.store.ui["collapsed"] = value
        self._schedule_save()
        self.t = Theme(self._effective_bg())
        self._apply_collapsed_view()
        if float(self.store.ui.get("alpha", 1.0)) < 0.999:
            self.root.after(40, self._refresh_colors)

    # -- 主题设置 --------------------------------------------------------
    def set_bg(self, color: str) -> None:
        if not is_hex_color(color):
            return
        color = color.lower()
        if len(color) == 4:
            color = "#" + "".join(c * 2 for c in color[1:])
        if color == KEY_COLOR:
            return
        if color == self.store.ui["bg"]:
            return
        self.store.ui["bg"] = color
        self.sampled = None
        self._schedule_save()
        self._refresh_colors()

    def set_alpha(self, value: float, commit: bool = False) -> None:
        value = max(MIN_ALPHA, min(MAX_ALPHA, float(value)))
        self.store.ui["alpha"] = round(value, 2)
        widget = getattr(self, "alpha_value", None)
        if widget is not None:
            try:
                if widget.winfo_exists():
                    widget.configure(text="%d%%" % round(self.store.ui["alpha"] * 100))
            except Exception:
                pass
        slider = getattr(self, "alpha_slider", None)
        if slider is not None:
            try:
                if slider.winfo_exists() and abs(slider.value - self.store.ui["alpha"]) > 0.005:
                    slider.set(self.store.ui["alpha"])
            except Exception:
                pass
        self._schedule_save()
        if commit:
            self._refresh_colors()

    def toggle_topmost(self) -> None:
        self.topmost = not self.topmost
        self.root.attributes("-topmost", self.topmost)
        self.store.ui["topmost"] = self.topmost
        self._schedule_save()
        redraw = self._icon_redrawers.get("pin")
        if redraw:
            try:
                redraw()
            except Exception:
                pass
        if self.settings_open:
            self.open_settings()

    # -- 渲染 -----------------------------------------------------------
    def _day_label(self) -> str:
        today = datetime.date.today()
        return "%d月%d日  %s" % (today.month, today.day, WEEKDAYS[today.weekday()])

    def refresh(self) -> None:
        self.day = today_key()
        if hasattr(self, "date_lbl") and self.date_lbl.winfo_exists():
            self.date_lbl.configure(text=self._day_label())
        redraw = self._icon_redrawers.get("pin")
        if redraw:
            try:
                redraw()
            except Exception:
                pass
        self.render()
        self._update_carry()
        self._draw_pill()

    def render(self) -> None:
        self.cancel_edit()
        for child in self.inner.winfo_children():
            child.destroy()
        self._rows = []
        self._indicator = tk.Frame(self.inner, bg=self.t.accent_fill, height=self.px(2))
        tasks = self.store.tasks(self.day)
        self._last_width = self.canvas.winfo_width()

        if not tasks:
            height = self.canvas.winfo_height()
            top = max(self.px(20), int((height - self.px(86)) / 2)) if height > 1 else self.px(40)
            holder = tk.Frame(self.inner, bg=self.t.bg)
            holder.pack(fill="both", expand=True, pady=(top, 0))
            tk.Label(holder, text="今天还没有计划", bg=self.t.bg, fg=self.t.sub,
                     font=self.f_task).pack()
            tk.Label(holder, text="在下面输入框里写一条，按回车即可保存", bg=self.t.bg,
                     fg=mix(self.t.bg, self.t.fg, 0.28), font=self.f_small).pack(pady=(self.px(6), 0))
        else:
            for index, task in enumerate(tasks):
                self._build_row(task, index)

        self._update_progress(tasks)
        self.inner.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        if self.settings_open:
            frame = getattr(self, "settings_frame", None)
            if frame is not None:
                try:
                    frame.lift()
                except Exception:
                    pass

    def _wrap_width(self) -> int:
        width = self.canvas.winfo_width()
        if width <= 1:
            width = self.root.winfo_width() - self.px(28)
        return max(self.px(110), width - self.px(104))

    def _build_row(self, task: dict, index: int) -> None:
        t = self.t
        done = bool(task.get("done"))
        row = tk.Frame(self.inner, bg=t.bg)
        row.pack(fill="x", padx=self.px(6))

        box = tk.Canvas(row, width=self.px(18), height=self.px(18), bg=t.bg,
                        highlightthickness=0, bd=0, cursor="hand2")
        box.pack(side="left", padx=(self.px(6), self.px(8)), pady=self.px(8))
        self._draw_check(box, done)

        label = tk.Label(row, text=task["text"], bg=t.bg,
                         fg=t.done if done else t.fg,
                         font=self.f_done if done else self.f_task,
                         anchor="w", justify="left", cursor="hand2",
                         wraplength=self._wrap_width())
        label.pack(side="left", fill="x", expand=True, pady=self.px(7))

        close = tk.Label(row, text="\u2715", bg=t.bg, fg=mix(t.bg, t.fg, 0.22),
                         font=self.f_btn, cursor="hand2", padx=self.px(6))
        close.pack(side="right", padx=(self.px(2), self.px(2)))

        record = TaskRow(task, row, box, label, close)
        self._rows.append(record)

        def enter(_e=None):
            if self._press is not None:
                return
            for widget in (row, box, label, close):
                try:
                    widget.configure(bg=t.hover)
                except Exception:
                    pass
            close.configure(fg=t.sub)

        def leave(_e=None):
            if self._press is not None:
                return
            for widget in (row, box, label, close):
                try:
                    widget.configure(bg=t.bg)
                except Exception:
                    pass
            close.configure(fg=mix(t.bg, t.fg, 0.22))

        for widget in (row, box, label, close):
            widget.bind("<Enter>", enter)
            widget.bind("<Leave>", leave)

        for widget in (row, box, label):
            widget.bind("<Button-1>", lambda e, r=record, i=index: self._row_press(e, r, i))
            widget.bind("<B1-Motion>", self._row_motion)
            widget.bind("<ButtonRelease-1>", self._row_release)
            widget.bind("<Button-3>", lambda e, r=record, i=index: self._row_menu(e, r, i))

        label.bind("<Double-Button-1>", lambda e, r=record: self.start_edit(r.task))
        close.bind("<Button-1>", lambda e, r=record: self.delete_task(r.task))

    def _draw_check(self, canvas: tk.Canvas, done: bool) -> None:
        t = self.t
        canvas.delete("all")
        size = self.px(18)
        pad = self.px(2)
        if done:
            canvas.create_oval(pad, pad, size - pad, size - pad,
                               fill=t.accent_fill, outline=t.accent_fill)
            canvas.create_line(self.px(5.4), self.px(9.2), self.px(8.2), self.px(12),
                               self.px(12.8), self.px(6.2),
                               fill="#ffffff", width=max(1, self.px(1.8)),
                               capstyle="round", joinstyle="round")
        else:
            canvas.create_oval(pad, pad, size - pad, size - pad,
                               fill=t.bg, outline=t.check_border,
                               width=max(1, self.px(1.4)))

    def _update_progress(self, tasks: list[dict]) -> None:
        total = len(tasks)
        done = sum(1 for x in tasks if x.get("done"))
        if hasattr(self, "prog_count") and self.prog_count.winfo_exists():
            self.prog_count.configure(text=("%d / %d" % (done, total)) if total else "—")
        self._draw_progress(done, total)

    def _draw_progress(self, done: int | None = None, total: int | None = None) -> None:
        if not hasattr(self, "prog_canvas") or not self.prog_canvas.winfo_exists():
            return
        if done is None or total is None:
            tasks = self.store.tasks(self.day)
            total = len(tasks)
            done = sum(1 for x in tasks if x.get("done"))
        t = self.t
        canvas = self.prog_canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 2 or height <= 1:
            return
        radius = height / 2.0
        canvas.create_line(radius, height / 2, width - radius, height / 2,
                           width=height, capstyle="round", fill=t.line)
        if total:
            end = radius + (width - 2 * radius) * (done / total)
            if end > radius + 0.7:
                canvas.create_line(radius, height / 2, end, height / 2,
                                   width=height, capstyle="round", fill=t.accent_fill)

    def _on_inner_configure(self, _event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self._inner_window, width=event.width)
        if abs(event.width - self._last_width) > self.px(10):
            if self._render_job:
                try:
                    self.root.after_cancel(self._render_job)
                except Exception:
                    pass
            self._render_job = self.root.after(140, self.render)

    # -- 行交互 ----------------------------------------------------------
    def _row_press(self, event, record: TaskRow, index: int) -> None:
        self._press = {"record": record, "index": index, "y": event.y_root, "moved": False}

    def _row_motion(self, event) -> None:
        if not self._press:
            return
        if abs(event.y_root - self._press["y"]) > self.px(4):
            self._press["moved"] = True
        if not self._press["moved"]:
            return
        self._show_indicator(self._target_index(event.y_root))

    def _row_release(self, _event) -> None:
        press = self._press
        self._press = None
        self._hide_indicator()
        if not press:
            return
        if press["moved"]:
            target = self._target_index(self.root.winfo_pointery())
            self.store.move(self.day, press["index"], target)
            self.store.save()
            self.render()
            return
        record = press["record"]
        if self._pending_click:
            try:
                self.root.after_cancel(self._pending_click)
            except Exception:
                pass
        self._pending_click = self.root.after(190, lambda: self._do_toggle(record.task))

    def _target_index(self, y_root: int) -> int:
        y = y_root - self.inner.winfo_rooty()
        for index, record in enumerate(self._rows):
            height = record.frame.winfo_height()
            if y < record.frame.winfo_y() + height / 2.0:
                return index
        return len(self._rows)

    def _show_indicator(self, target: int) -> None:
        if self._indicator is None:
            return
        if self._rows and target < len(self._rows):
            y = self._rows[target].frame.winfo_y()
        elif self._rows:
            last = self._rows[-1].frame
            y = last.winfo_y() + last.winfo_height()
        else:
            y = 0
        width = max(self.px(40), self.inner.winfo_width() - self.px(20))
        self._indicator.place(x=self.px(10), y=max(0, y - self.px(1)), width=width,
                              height=self.px(2))
        self._indicator.lift()

    def _hide_indicator(self) -> None:
        if self._indicator is not None:
            self._indicator.place_forget()

    def _do_toggle(self, task: dict) -> None:
        self._pending_click = None
        self.store.toggle(self.day, task.get("id"))
        self.store.save()
        self.render()
        self._draw_pill()

    # -- 编辑 -----------------------------------------------------------
    def start_edit(self, task: dict) -> None:
        if self._pending_click:
            try:
                self.root.after_cancel(self._pending_click)
            except Exception:
                pass
            self._pending_click = None
        self.commit_edit()
        record = next((r for r in self._rows if r.task.get("id") == task.get("id")), None)
        if record is None:
            return
        self.cancel_edit()
        label = record.label
        label.update_idletasks()
        entry = tk.Entry(record.frame, font=self.f_task, bd=0, relief="flat",
                         bg=self.t.field, fg=self.t.fg, insertbackground=self.t.fg,
                         highlightthickness=1, highlightbackground=self.t.accent,
                         highlightcolor=self.t.accent)
        entry.insert(0, task.get("text", ""))
        entry.select_range(0, "end")
        entry.place(x=label.winfo_x(), y=max(0, label.winfo_y() - self.px(1)),
                    width=max(self.px(60), label.winfo_width()),
                    height=label.winfo_height() + self.px(2))
        entry.focus_set()
        self._edit = {"task": task, "entry": entry, "label": label}

        entry.bind("<Return>", lambda e: self.commit_edit())
        entry.bind("<Escape>", lambda e: self.cancel_edit())
        entry.bind("<FocusOut>", lambda e: self.commit_edit())

    def commit_edit(self) -> None:
        state = self._edit
        if not state:
            return
        self._edit = None
        text = state["entry"].get().strip()
        try:
            state["entry"].destroy()
        except Exception:
            pass
        task = state["task"]
        if text and text != task.get("text"):
            self.store.rename(self.day, task.get("id"), text)
            self.store.save()
            if state["label"].winfo_exists():
                state["label"].configure(text=text)
            self.render()
        elif not text:
            self.render()

    def cancel_edit(self) -> None:
        state = self._edit
        if not state:
            return
        self._edit = None
        try:
            state["entry"].destroy()
        except Exception:
            pass

    # -- 任务操作 -------------------------------------------------------
    def delete_task(self, task: dict) -> None:
        self.store.delete(self.day, task.get("id"))
        self.store.save()
        self.render()
        self._update_carry()
        self._draw_pill()

    def clear_done(self) -> None:
        self.store.clear_done(self.day)
        self.store.save()
        self.render()
        self._draw_pill()

    def clear_today(self) -> None:
        if not self.store.tasks(self.day):
            return
        if self._confirm("清空今天所有的计划？"):
            self.store.days[self.day] = []
            self.store.save()
            self.render()
            self._draw_pill()

    def move_task(self, task: dict, delta: int) -> None:
        tasks = self.store.tasks(self.day)
        index = next((i for i, x in enumerate(tasks) if x.get("id") == task.get("id")), -1)
        if index < 0:
            return
        target = index + delta
        if target < 0 or target >= len(tasks):
            return
        self.store.move(self.day, index, target + (1 if delta > 0 else 0))
        self.store.save()
        self.render()

    def _confirm(self, text: str) -> bool:
        try:
            return bool(messagebox.askyesno(APP_NAME, text, parent=self.root))
        except Exception:
            return False

    # -- 右键菜单 -------------------------------------------------------
    def _row_menu(self, event, record: TaskRow, index: int) -> None:
        t = self.t
        menu = tk.Menu(self.root, tearoff=0, bg=t.bg, fg=t.fg,
                       activebackground=t.accent_fill, activeforeground=t.on_accent, bd=0)
        menu.add_command(label="编辑", command=lambda: self.start_edit(record.task))
        menu.add_command(label="上移", command=lambda: self.move_task(record.task, -1))
        menu.add_command(label="下移", command=lambda: self.move_task(record.task, 1))
        menu.add_separator()
        menu.add_command(label="删除", command=lambda: self.delete_task(record.task))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _list_menu(self, event) -> None:
        t = self.t
        menu = tk.Menu(self.root, tearoff=0, bg=t.bg, fg=t.fg,
                       activebackground=t.accent_fill, activeforeground=t.on_accent, bd=0)
        menu.add_command(label="清除已完成的计划", command=self.clear_done)
        menu.add_command(label="清空今天的计划", command=self.clear_today)
        menu.add_separator()
        menu.add_command(label="设置…", command=self.open_settings)
        menu.add_command(label="收起", command=lambda: self.set_collapsed(True))
        menu.add_separator()
        menu.add_command(label="退出每日计划", command=self.close)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # -- 顺延 -----------------------------------------------------------
    def _update_carry(self) -> None:
        if not hasattr(self, "carry_bar") or not self.carry_bar.winfo_exists():
            return
        dismissed = self.store.ui.get("carry_dismissed") == self.day
        carried = self.store.ui.get("carried") == self.day
        if dismissed or carried:
            self.carry_bar.pack_forget()
            return
        source, left = self.store.unfinished_before(self.day)
        if not left:
            self.carry_bar.pack_forget()
            return
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        when = "昨天" if source == yesterday else source[5:].replace("-", "/")
        self.carry_lbl.configure(text="%s还有 %d 项没完成" % (when, len(left)))
        self.carry_bar.pack(side="top", fill="x", padx=self.px(12),
                            pady=(self.px(6), 0), before=self.list_wrap)

    def carry_over(self) -> None:
        _source, left = self.store.unfinished_before(self.day)
        for task in left:
            self.store.days.setdefault(self.day, []).append(
                {"id": uuid.uuid4().hex[:12], "text": task["text"], "done": False})
        self.store.ui["carried"] = self.day
        self.store.save()
        self.carry_bar.pack_forget()
        self.render()
        self._draw_pill()

    def dismiss_carry(self) -> None:
        self.store.ui["carry_dismissed"] = self.day
        self.store.save()
        self.carry_bar.pack_forget()

    # -- 检查更新 -------------------------------------------------------
    def _update_status_text(self) -> str:
        if self._update_state == "available" and self._update_info:
            return "发现新版本 v%s" % self._update_info.get("version", "")
        if self._update_state == "latest":
            return "已是最新版本"
        if self._update_state == "error":
            return self._update_error or "检查失败"
        if self._update_state == "downloading":
            return "正在下载新版本…"
        return "可以手动检查是否有新版本"

    def _set_update_status(self, text: str) -> None:
        self._update_error = text if self._update_state == "error" else self._update_error
        label = getattr(self, "update_status", None)
        if label is not None:
            try:
                if label.winfo_exists():
                    label.configure(text=text)
            except Exception:
                pass

    def _show_update_bar(self, text: str) -> None:
        if not hasattr(self, "update_bar") or not self.update_bar.winfo_exists():
            return
        if self.collapsed:
            self._draw_pill()
            return
        self.update_lbl.configure(text=text)
        carry = getattr(self, "carry_bar", None)
        before = carry if (carry is not None and carry.winfo_ismapped()) else self.list_wrap
        self.update_bar.pack(side="top", fill="x", padx=self.px(12),
                             pady=(self.px(6), 0), before=before)

    def dismiss_update(self) -> None:
        if hasattr(self, "update_bar") and self.update_bar.winfo_exists():
            self.update_bar.pack_forget()

    def start_update_check(self, manual: bool = True) -> None:
        if self._update_thread and self._update_thread.is_alive():
            return
        self._set_update_status("正在检查…")
        self._update_thread = threading.Thread(target=self._update_worker,
                                               args=(manual,), daemon=True)
        self._update_thread.start()

    def _update_worker(self, manual: bool) -> None:
        try:
            info = fetch_latest_release()
        except Exception as error:
            self.root.after(0, lambda: self._on_update_result(None, str(error), manual))
            return
        self.root.after(0, lambda: self._on_update_result(info, "", manual))

    def _on_update_result(self, info, error, manual) -> None:
        if error or not info:
            self._update_state = "error"
            self._update_error = str(error)[:80]
            self._set_update_status("检查失败：网络不通或被拦截")
            log("update check failed: %s" % error)
            return
        latest = info.get("version") or ""
        self._update_info = info
        if version_tuple(latest) > version_tuple(VERSION):
            self._update_state = "available"
            self._set_update_status("发现新版本 v%s" % latest)
            self._show_update_bar("发现新版本 v%s" % latest)
            log("update available: %s" % latest)
        else:
            self._update_state = "latest"
            self._update_error = ""
            self._set_update_status("已是最新版本（v%s）" % VERSION)
            self.dismiss_update()

    def start_update(self) -> None:
        info = self._update_info or {}
        if not is_frozen() or not info.get("exe_url"):
            self._open_url(info.get("page") or UPDATE_PAGE)
            self._set_update_status("已打开下载页面")
            return
        if self._update_thread and self._update_thread.is_alive():
            return
        self._update_state = "downloading"
        self._set_update_status("正在下载新版本…")
        try:
            if self.update_go.winfo_exists():
                self.update_go.configure(text="下载中…")
        except Exception:
            pass
        self._update_thread = threading.Thread(target=self._download_worker,
                                               args=(info["exe_url"],), daemon=True)
        self._update_thread.start()

    def _download_worker(self, url: str) -> None:
        dest = os.path.join(os.path.dirname(sys.executable), "每日计划.update.exe")
        try:
            download_file(url, dest)
        except Exception as error:
            self.root.after(0, lambda: self._on_update_failed(str(error)))
            return
        self.root.after(0, lambda: self._on_downloaded(dest))

    def _on_update_failed(self, message: str) -> None:
        self._update_state = "error"
        self._update_error = message[:80]
        try:
            if self.update_go.winfo_exists():
                self.update_go.configure(text="立即更新")
        except Exception:
            pass
        self._set_update_status("下载失败，可去 Releases 手动下载")
        self._show_update_bar("下载失败，可去 Releases 手动下载")
        log("update download failed: %s" % message)

    def _on_downloaded(self, path: str) -> None:
        try:
            exe = swap_running_exe(path)
        except Exception as error:
            self._on_update_failed("替换失败：%s" % error)
            return
        log("update swapped, restarting")
        release_single_instance()
        try:
            subprocess.Popen([exe], close_fds=True)
        except Exception:
            pass
        self.close()

    def _open_url(self, url: str) -> None:
        try:
            os.startfile(url)
        except Exception:
            pass

    def toggle_auto_check(self) -> None:
        self.store.ui["auto_check"] = not bool(self.store.ui.get("auto_check"))
        self._schedule_save()
        if self.settings_open:
            self.open_settings()

    # -- 输入框 ---------------------------------------------------------
    def _sync_hint(self) -> None:
        if not hasattr(self, "hint") or not self.hint.winfo_exists():
            return
        try:
            text = self.entry.get()
            focused = self.root.focus_get() is self.entry
        except Exception:
            return
        if (not focused) and (text == ""):
            self.hint.place(x=self.px(11), rely=0.5, anchor="w")
            self.hint.lift()
        else:
            self.hint.place_forget()

    def add_from_entry(self) -> None:
        text = self.entry.get().strip()
        if not text:
            self.entry.focus_set()
            return
        self.store.add(self.day, text)
        self.store.save()
        self.entry.delete(0, "end")
        self.entry.focus_set()
        self._sync_hint()
        self.render()
        self._scroll_to_end()
        self._update_carry()
        self._draw_pill()

    def _scroll_to_end(self) -> None:
        self.inner.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(1.0)

    # -- 设置面板 -------------------------------------------------------
    def open_settings(self) -> None:
        self.cancel_edit()
        self.settings_open = True
        t = self.t

        if getattr(self, "settings_frame", None) is not None:
            try:
                self.settings_frame.destroy()
            except Exception:
                pass

        frame = tk.Frame(self.body, bg=t.bg)
        frame.place(x=0, y=0, relwidth=1, relheight=1)
        frame.lift()
        self.settings_frame = frame

        head = tk.Frame(frame, bg=t.bg)
        head.pack(side="top", fill="x", padx=self.px(14), pady=(self.px(8), self.px(4)))
        tk.Label(head, text="设置", bg=t.bg, fg=t.fg, font=self.f_title,
                 anchor="w").pack(side="left")
        back = tk.Label(head, text="返回", bg=t.bg, fg=t.accent, font=self.f_btn,
                        cursor="hand2", padx=self.px(6))
        back.pack(side="right")
        back.bind("<Button-1>", lambda e: self.close_settings())
        back.bind("<Enter>", lambda e: back.configure(bg=t.hover))
        back.bind("<Leave>", lambda e: back.configure(bg=t.bg))

        padded = tk.Frame(frame, bg=t.bg)
        padded.pack(side="top", fill="both", expand=True, padx=self.px(14))
        self.settings_canvas = tk.Canvas(padded, bg=t.bg, highlightthickness=0, bd=0,
                                         yscrollincrement=self.px(20))
        self.settings_canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(self.settings_canvas, bg=t.bg)
        body_win = self.settings_canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda e: self.settings_canvas.configure(
            scrollregion=self.settings_canvas.bbox("all")))
        self.settings_canvas.bind("<Configure>", lambda e: self.settings_canvas.itemconfigure(
            body_win, width=e.width))

        # 背景颜色
        tk.Label(body, text="背景颜色", bg=t.bg, fg=t.sub, font=self.f_small,
                 anchor="w").pack(side="top", anchor="w")
        swatches = tk.Frame(body, bg=t.bg)
        swatches.pack(side="top", anchor="w", pady=(self.px(6), self.px(2)))
        for name, color in PRESETS:
            self._swatch(swatches, color, color == self.store.ui["bg"])

        custom = tk.Label(swatches, text="自定义…", bg=t.bg, fg=t.accent, font=self.f_tiny,
                          cursor="hand2", padx=self.px(6), pady=self.px(3))
        custom.pack(side="left", padx=(self.px(4), 0))
        custom.bind("<Button-1>", lambda e: self._pick_color())

        # 背景透明度
        alpha_row = tk.Frame(body, bg=t.bg)
        alpha_row.pack(side="top", fill="x", pady=(self.px(10), 0))
        tk.Label(alpha_row, text="背景透明度", bg=t.bg, fg=t.sub, font=self.f_small,
                 anchor="w").pack(side="left")
        self.alpha_value = tk.Label(alpha_row, text="%d%%" % round(self.store.ui["alpha"] * 100),
                                    bg=t.bg, fg=t.sub, font=self.f_small, anchor="e")
        self.alpha_value.pack(side="right")

        self.alpha_slider = AlphaSlider(body, t, self.px, self.store.ui["alpha"],
                                        self._on_alpha_slider, self._on_alpha_commit)
        self.alpha_slider.pack(side="top", fill="x", pady=(0, self.px(4)))

        # 置顶
        self.topmost_btn = tk.Label(body, text="窗口置顶：%s" % ("开" if self.topmost else "关"),
                                    bg=t.field, fg=t.fg, font=self.f_small, anchor="w",
                                    padx=self.px(10), pady=self.px(6), cursor="hand2")
        self.topmost_btn.pack(side="top", fill="x", pady=(self.px(10), 0))
        self.topmost_btn.bind("<Button-1>", lambda e: self.toggle_topmost())

        # 版本与更新
        tk.Label(body, text="版本与更新", bg=t.bg, fg=t.sub, font=self.f_small,
                 anchor="w").pack(side="top", anchor="w", pady=(self.px(10), self.px(4)))
        ver_row = tk.Frame(body, bg=t.bg)
        ver_row.pack(side="top", fill="x")
        tk.Label(ver_row, text="当前版本 v" + VERSION, bg=t.bg, fg=t.fg,
                 font=self.f_small).pack(side="left")
        check_btn = tk.Label(ver_row, text="检查更新", bg=t.field, fg=t.accent,
                             font=self.f_tiny, cursor="hand2",
                             padx=self.px(10), pady=self.px(3))
        check_btn.pack(side="right")
        check_btn.bind("<Button-1>", lambda e: self.start_update_check(True))
        check_btn.bind("<Enter>", lambda e: check_btn.configure(bg=t.hover))
        check_btn.bind("<Leave>", lambda e: check_btn.configure(bg=t.field))

        self.update_status = tk.Label(body, text=self._update_status_text(), bg=t.bg,
                                      fg=mix(t.bg, t.fg, 0.34), font=self.f_tiny, anchor="w")
        self.update_status.pack(side="top", anchor="w", pady=(self.px(2), 0))

        auto_on = bool(self.store.ui.get("auto_check"))
        auto = tk.Label(body, text=("%s 启动时检查更新（需要联网）" % ("[✓]" if auto_on else "[  ]")),
                        bg=t.bg, fg=t.sub, font=self.f_tiny, anchor="w", cursor="hand2")
        auto.pack(side="top", anchor="w", pady=(self.px(3), 0))
        auto.bind("<Button-1>", lambda e: self.toggle_auto_check())

        # 数据位置
        tk.Label(body, text="数据目录", bg=t.bg, fg=mix(t.bg, t.fg, 0.32),
                 font=self.f_tiny, anchor="w").pack(side="top", anchor="w",
                                                    pady=(self.px(10), self.px(1)))
        tk.Label(body, text=app_dir(), bg=t.bg, fg=mix(t.bg, t.fg, 0.32),
                 font=self.f_tiny, anchor="w", justify="left",
                 wraplength=self.px(290)).pack(side="top", anchor="w")

        # 底部
        foot = tk.Frame(frame, bg=t.bg)
        foot.pack(side="bottom", fill="x", padx=self.px(14), pady=self.px(8))
        quit_btn = tk.Label(foot, text="退出每日计划", bg=t.bg, fg=t.danger, font=self.f_small,
                            cursor="hand2", pady=self.px(4))
        quit_btn.pack(side="left")
        quit_btn.bind("<Button-1>", lambda e: self.close())
        tk.Label(foot, text="v" + VERSION, bg=t.bg, fg=mix(t.bg, t.fg, 0.32),
                 font=self.f_tiny).pack(side="right")

    def _swatch(self, parent: tk.Frame, color: str, selected: bool) -> None:
        t = self.t
        size = self.px(24)
        canvas = tk.Canvas(parent, width=size, height=size, bg=t.bg,
                           highlightthickness=0, bd=0, cursor="hand2")
        canvas.pack(side="left", padx=(0, self.px(5)))
        if selected:
            canvas.create_oval(0, 0, size - 1, size - 1,
                               outline=t.accent, width=max(1, self.px(2)))
        inset = self.px(4) if selected else self.px(3)
        canvas.create_oval(inset, inset, size - inset, size - inset,
                           fill=color, outline=t.check_border,
                           width=max(1, self.px(1)))
        canvas.bind("<Button-1>", lambda e, c=color: self.set_bg(c))

    def _on_alpha_slider(self, value: float) -> None:
        # 拖动过程中只更新数值，松手才整体重绘（重建会打断拖动）
        self.set_alpha(value, commit=False)

    def _on_alpha_commit(self, value: float) -> None:
        self.set_alpha(value, commit=True)

    def _pick_color(self) -> None:
        try:
            _rgb, color = colorchooser.askcolor(color=self.store.ui["bg"], parent=self.root,
                                                title="选择背景颜色")
        except Exception:
            return
        if color:
            self.set_bg(color)

    def close_settings(self) -> None:
        self.settings_open = False
        frame = getattr(self, "settings_frame", None)
        if frame is not None:
            try:
                frame.destroy()
            except Exception:
                pass
        self.settings_frame = None
        self.alpha_value = None
        self.alpha_slider = None
        self.topmost_btn = None
        self.update_status = None
        self.settings_canvas = None

    # -- 滚动 -----------------------------------------------------------
    def _on_wheel(self, event) -> None:
        if self.collapsed:
            return
        if self.settings_open:
            canvas = getattr(self, "settings_canvas", None)
            if canvas is not None:
                try:
                    if canvas.winfo_exists():
                        first, last = canvas.yview()
                        if first > 0.0 or last < 1.0:
                            canvas.yview_scroll(-2 if event.delta > 0 else 2, "units")
                except Exception:
                    pass
            return
        first, last = self.canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return
        self.canvas.yview_scroll(-2 if event.delta > 0 else 2, "units")

    # -- 定时 -----------------------------------------------------------
    def _tick(self) -> None:
        try:
            if today_key() != self.day:
                self.refresh()
                self._scroll_to_end()
        finally:
            self.root.after(18000, self._tick)

    # -- 退出 -----------------------------------------------------------
    def close(self) -> None:
        self._remember_geometry()
        try:
            if self._save_job:
                self.root.after_cancel(self._save_job)
        except Exception:
            pass
        self.store.save()
        self.root.destroy()


# --------------------------------------------------------------------------
def probe() -> None:
    import traceback as _tb
    info = [
        "version=%s" % VERSION,
        "frozen=%s" % bool(getattr(sys, "frozen", False)),
        "exe=%s" % sys.executable,
        "python=%s" % sys.version.split()[0],
        "appdata=%s" % os.environ.get("APPDATA"),
        "data=%s" % data_path(),
    ]
    for line in info:
        print(line)
        log(line)
    enable_dpi_awareness()
    print("dpi ok")
    print("single_instance=%s" % claim_single_instance())
    try:
        root = tk.Tk()
        root.withdraw()
        root.update()
        root.destroy()
        print("tkinter ok")
    except Exception:
        text = "tkinter FAILED\n" + _tb.format_exc()
        print(text)
        log(text)
    print("probe done")


def headless_update_check() -> None:
    """`每日计划.exe --check-update`：不开窗口，检查并自动更新。"""
    cleanup_update_leftovers()
    log("headless update check")
    try:
        info = fetch_latest_release()
    except Exception as error:
        print("check failed: %s" % error)
        return
    latest = info.get("version") or ""
    print("local=%s latest=%s" % (VERSION, latest))
    if version_tuple(latest) <= version_tuple(VERSION):
        print("already latest")
        return
    if not is_frozen():
        print("source mode, open page:", info.get("page"))
        return
    url = info.get("exe_url") or ""
    if not url:
        print("no exe asset")
        return
    dest = os.path.join(os.path.dirname(sys.executable), "每日计划.update.exe")
    download_file(url, dest)
    exe = swap_running_exe(dest)
    print("updated to %s -> %s" % (latest, exe))
    subprocess.Popen([exe], close_fds=True)


def main() -> None:
    log("--- start %s ---" % VERSION)
    enable_dpi_awareness()
    if not claim_single_instance():
        return
    cleanup_update_leftovers()
    root = tk.Tk()
    root.title(APP_NAME)
    DailyPlanApp(root)
    log("ui built")
    root.mainloop()
    log("--- exit ---")


if __name__ == "__main__":
    try:
        if "--probe" in sys.argv:
            probe()
        elif "--check-update" in sys.argv:
            headless_update_check()
        else:
            main()
    except BaseException:
        import traceback
        log("CRASH\n" + traceback.format_exc())
        raise
