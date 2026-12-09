# -*- coding: utf-8 -*-
"""每日计划 · Windows 桌面小挂件

v1.1
  · 设置面板：背景颜色（预设 + 自定义取色）、整窗透明度、置顶开关
  · 收起后变成贴边小长条，可停靠在屏幕左右两侧，占用面积很小
  · 输入框提示改为浮层，输入框本身永远是空的（不会再把提示词写进计划）
  · 已添加的计划可以反复编辑（双击文字 / 右键菜单）
  · 支持按住拖动排序，右键菜单也能上移、下移
  · 关闭入口移出右上角（改为右键菜单 / 设置面板），避免误触
  · 输入框跟随窗口宽度：窗口缩小时列表收缩，输入框始终保留
"""

from __future__ import annotations

import ctypes
import datetime
import json
import os
import sys
import uuid
import tkinter as tk
from tkinter import colorchooser, font as tkfont
from tkinter import messagebox

VERSION = "1.1.0"
APP_NAME = "每日计划"
MUTEX_NAME = "Local\\DailyPlanWidget.v1"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
HINT = "添加今天的计划，按回车保存"
FONT_UI = "Microsoft YaHei UI"

# 预设底色：(名字, 颜色)
PRESETS = [
    ("白", "#ffffff"),
    ("米黄", "#fbf4e4"),
    ("浅灰", "#f1f2f4"),
    ("浅蓝", "#e9f1fb"),
    ("浅绿", "#e9f4ec"),
    ("深灰", "#2b2d31"),
    ("墨黑", "#141517"),
]

MIN_W, MIN_H = 250, 210          # 逻辑像素，会按缩放换算
MIN_ALPHA, MAX_ALPHA = 0.40, 1.0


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
    """把 b 按 ratio 混进 a。"""
    ra, ga, ba = hex_to_rgb(color_a)
    rb, gb, bb = hex_to_rgb(color_b)
    return rgb_to_hex((ra + (rb - ra) * ratio, ga + (gb - ga) * ratio, ba + (bb - ba) * ratio))


def luminance(color: str) -> float:
    r, g, b = (c / 255.0 for c in hex_to_rgb(color))

    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def is_hex_color(value: str) -> bool:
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
    """由背景色推导出整套配色，深色底自动切成浅色字。"""

    def __init__(self, bg: str):
        self.bg = bg if is_hex_color(bg) else "#ffffff"
        self.dark = luminance(self.bg) < 0.42
        fg = "#f2f3f6" if self.dark else "#1f2328"
        self.fg = fg
        self.sub = mix(self.bg, fg, 0.46)
        self.done = mix(self.bg, fg, 0.36)
        self.line = mix(self.bg, fg, 0.12)
        self.head = mix(self.bg, fg, 0.045)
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


_APP_DIR_CACHE: str | None = None


def app_dir() -> str:
    """找一个真的能写入的数据目录。

    %APPDATA% 在某些环境（权限被改过、企业策略、沙箱）下会拒绝写入，
    那样计划会静默保存失败；所以这里逐个候选做一次真实写入测试，取第一个可用的。
    """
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
        beside = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "DailyPlan-data")
        candidates.append(beside)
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


def log(message: str) -> None:
    """轻量日志：出错时用户能把这段发出来。"""
    try:
        with open(os.path.join(app_dir(), "app.log"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message))
    except Exception as error:      # 日志失败不能影响主流程
        try:
            print("[log] failed: %r" % (error,), flush=True)
        except Exception:
            pass


def data_path() -> str:
    return os.path.join(app_dir(), "plan.json")


def claim_single_instance() -> bool:
    """已有实例时把它叫到前面并返回 False；否则返回 True。"""
    try:
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        already = (handle == 0) or (kernel32.GetLastError() == 183)  # ERROR_ALREADY_EXISTS
        if not already:
            return True
        hwnd = user32.FindWindowW(None, APP_NAME)
        if not hwnd:
            log("mutex exists but no window found; starting anyway")
            return True
        user32.ShowWindow(hwnd, 9)          # SW_RESTORE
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
        }
        self._load()

    # -- 读写 -----------------------------------------------------------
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
            # 老版本把状态放在 window 里，迁移到 ui
            for key in ("collapsed", "topmost"):
                if key in window:
                    self.ui[key] = bool(window[key])
        ui = raw.get("ui")
        if isinstance(ui, dict):
            self.ui.update({k: v for k, v in ui.items() if k in self.ui})
        if not is_hex_color(str(self.ui.get("bg"))):
            self.ui["bg"] = "#ffffff"
        try:
            self.ui["alpha"] = max(MIN_ALPHA, min(MAX_ALPHA, float(self.ui.get("alpha", 1.0))))
        except Exception:
            self.ui["alpha"] = 1.0

    def save(self) -> None:
        payload = {
            "version": 2,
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

    # -- 顺延 -----------------------------------------------------------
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
    """自绘的透明度滑杆：系统 Scale 在深色底上几乎看不见。"""

    def __init__(self, parent, theme, px, value, on_change):
        super().__init__(parent, bg=theme.bg, height=px(24), highlightthickness=0, bd=0,
                         cursor="hand2")
        self.theme = theme
        self.px = px
        self.value = value
        self.on_change = on_change
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._press)

    def set(self, value: float) -> None:
        self.value = max(MIN_ALPHA, min(MAX_ALPHA, float(value)))
        self.draw()

    def _press(self, event) -> None:
        width = self.winfo_width()
        pad = self.px(9)
        span = max(1, width - 2 * pad)
        ratio = max(0.0, min(1.0, (event.x - pad) / float(span)))
        value = MIN_ALPHA + (MAX_ALPHA - MIN_ALPHA) * ratio
        self.value = value
        self.draw()
        self.on_change(value)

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
        self._press = None            # 行上的按下状态（点击 / 拖动排序）
        self._pending_click = None
        self._drag_state = None       # 拖动窗口
        self._resize_state = None     # 拖动缩放
        self._edit = None             # 正在编辑：{"task","entry","label"}
        self._save_job = None
        self._render_job = None
        self._last_width = 0
        self._indicator = None

        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.t = Theme(self.store.ui["bg"])
        self._make_fonts()
        self._build_ui()
        self._apply_collapsed_view()
        self.root.attributes("-topmost", self.topmost)
        self.root.attributes("-alpha", self.store.ui["alpha"])
        self.refresh()

        self.root.bind("<Configure>", self._on_root_configure)
        self.root.bind_all("<MouseWheel>", self._on_wheel)
        self.root.after(20000, self._tick)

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

    # -- 构建界面 --------------------------------------------------------
    def _build_ui(self) -> None:
        t = self.t
        root = self.root
        root.configure(bg=t.line)
        root.overrideredirect(True)

        self.shell = tk.Frame(root, bg=t.bg)
        self.shell.pack(side="top", fill="both", expand=True, padx=1, pady=1)

        # ---- 收起后的贴边长条 ----
        self.pill = tk.Canvas(self.shell, bg=t.bg, highlightthickness=0, bd=0, cursor="hand2")
        self.pill.bind("<Configure>", lambda e: self._draw_pill())
        self.pill.bind("<Button-1>", self._pill_press)
        self.pill.bind("<B1-Motion>", self._pill_motion)
        self.pill.bind("<ButtonRelease-1>", self._pill_release)
        self.pill.bind("<Button-3>", self._pill_menu)

        # ---- 标题栏 ----
        self.header = tk.Frame(self.shell, bg=t.head)
        self.header.pack(side="top", fill="x")

        head_left = tk.Frame(self.header, bg=t.head)
        head_left.pack(side="left", fill="x", expand=True, padx=(self.px(14), 0), pady=self.px(9))

        self.title_lbl = tk.Label(head_left, text=APP_NAME, bg=t.head, fg=t.fg,
                                  font=self.f_title, anchor="w")
        self.title_lbl.pack(side="top", anchor="w")
        self.date_lbl = tk.Label(head_left, text="", bg=t.head, fg=t.sub,
                                 font=self.f_date, anchor="w")
        self.date_lbl.pack(side="top", anchor="w", pady=(self.px(1), 0))

        head_right = tk.Frame(self.header, bg=t.head)
        head_right.pack(side="right", padx=(0, self.px(10)), pady=(self.px(9), 0))

        self.btn_settings = self._header_button(head_right, "设置", self.open_settings)
        self.btn_pin = self._header_button(head_right, "置顶", self.toggle_topmost)
        self.btn_fold = self._header_button(head_right, "收起", lambda: self.set_collapsed(True))

        for widget in (self.header, head_left, self.title_lbl, self.date_lbl):
            widget.bind("<Button-1>", self._drag_press)
            widget.bind("<B1-Motion>", self._drag_motion)
            widget.bind("<ButtonRelease-1>", self._drag_release)

        self.header_line = tk.Frame(self.shell, bg=t.line, height=1)
        self.header_line.pack(side="top", fill="x")

        # ---- 主体 ----
        self.body = tk.Frame(self.shell, bg=t.bg)
        self.body.pack(side="top", fill="both", expand=True)

        # 进度
        self.prog_area = tk.Frame(self.body, bg=t.bg)
        self.prog_area.pack(side="top", fill="x", padx=self.px(14), pady=(self.px(11), self.px(4)))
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

        # 底部输入框：先于列表 pack，保证窗口变小时列表先收缩
        self.footer = tk.Frame(self.body, bg=t.bg)
        self.footer.pack(side="bottom", fill="x", padx=self.px(14), pady=self.px(10))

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

        # 提示语是浮层，输入框本身永远为空 —— 不会再被写进计划里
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
        self.carry_btn = tk.Label(self.carry_bar, text="一键顺延", bg=t.accent_fill, fg=t.on_accent,
                                  font=self.f_small, cursor="hand2",
                                  padx=self.px(8), pady=self.px(1))
        self.carry_btn.pack(side="right", padx=(0, self.px(8)), pady=self.px(4))
        self.carry_btn.bind("<Button-1>", lambda e: self.carry_over())
        self.carry_dismiss.bind("<Button-1>", lambda e: self.dismiss_carry())

        # 列表
        self.list_wrap = tk.Frame(self.body, bg=t.bg)
        self.list_wrap.pack(side="top", fill="both", expand=True, pady=(self.px(6), 0))
        self.canvas = tk.Canvas(self.list_wrap, bg=t.bg, highlightthickness=0, bd=0,
                                yscrollincrement=self.px(24))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Button-3>", self._list_menu)
        self.inner = tk.Frame(self.canvas, bg=t.bg)
        self._inner_window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner_configure)

        # 缩放手柄
        self.grip = tk.Label(self.shell, text="\u25e2", bg=t.bg, fg=t.line,
                             font=self.f_small, cursor="size_nw_se")
        self.grip.bind("<Button-1>", self._resize_press)
        self.grip.bind("<B1-Motion>", self._resize_motion)
        self.grip.bind("<ButtonRelease-1>", self._resize_release)

        self.header.bind("<Button-3>", self._header_menu)
        self.canvas.bind("<Button-3>", self._list_menu)

    def _header_button(self, parent: tk.Frame, text: str, command) -> tk.Label:
        t = self.t
        btn = tk.Label(parent, text=text, bg=t.head, fg=t.sub, font=self.f_btn,
                       cursor="hand2", padx=self.px(7), pady=self.px(2))
        btn.pack(side="left", padx=(self.px(2), 0))
        btn.bind("<Button-1>", lambda e: command())
        btn.bind("<Enter>", lambda e: btn.configure(bg=t.hover, fg=t.fg))
        btn.bind("<Leave>", lambda e: btn.configure(bg=t.head))
        return btn

    # -- 主题 -----------------------------------------------------------
    def _rebuild(self) -> None:
        """换配色后整窗重建：销毁 shell 再按新主题重建。"""
        was_settings = self.settings_open
        self.cancel_edit()
        self.close_settings()
        for widget in self.root.winfo_children():
            widget.destroy()
        self._rows = []
        self._indicator = None
        self._build_ui()
        self.refresh()
        self._apply_collapsed_view()
        if was_settings:
            self.open_settings()

    def set_bg(self, color: str) -> None:
        if not is_hex_color(color):
            return
        color = color.lower()
        if len(color) == 4:
            color = "#" + "".join(c * 2 for c in color[1:])
        if color == self.t.bg:
            return
        self.store.ui["bg"] = color
        self.t = Theme(color)
        self._schedule_save()
        self._rebuild()

    def set_alpha(self, value: float) -> None:
        value = max(MIN_ALPHA, min(MAX_ALPHA, float(value)))
        self.store.ui["alpha"] = round(value, 2)
        self.root.attributes("-alpha", self.store.ui["alpha"])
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

    def toggle_topmost(self) -> None:
        self.topmost = not self.topmost
        self.root.attributes("-topmost", self.topmost)
        self.store.ui["topmost"] = self.topmost
        self._schedule_save()
        button = getattr(self, "btn_pin", None)
        if button is not None:
            try:
                if button.winfo_exists():
                    button.configure(fg=self.t.accent if self.topmost else self.t.sub)
            except Exception:
                pass
        if self.settings_open:
            self.open_settings()

    # -- 几何 -----------------------------------------------------------
    def _apply_collapsed_view(self) -> None:
        if self.collapsed:
            for widget in (self.header, self.header_line, self.body):
                widget.pack_forget()
            self.grip.place_forget()
            self.pill.pack(side="top", fill="both", expand=True)
            self._size_pill()
            self._draw_pill()
        else:
            self.pill.pack_forget()
            self.header.pack(side="top", fill="x")
            self.header_line.pack(side="top", fill="x")
            self.body.pack(side="top", fill="both", expand=True)
            self.grip.place(relx=1.0, rely=1.0, anchor="se",
                            x=-self.px(4), y=-self.px(3))
            self._restore_geometry()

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
        w = self.px(38)
        h = self.px(132)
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
        if event.widget is not self.root or self.collapsed:
            return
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
            self.store.ui["w"] = self.root.winfo_width()
            self.store.ui["h"] = self.root.winfo_height()
        self.collapsed = value
        self.store.ui["collapsed"] = value
        self._schedule_save()
        self._apply_collapsed_view()

    def _pill_press(self, event) -> None:
        self._drag_state = (event.x_root, event.y_root, self.root.winfo_x(),
                            self.root.winfo_y(), False)

    def _pill_motion(self, event) -> None:
        if not self._drag_state:
            return
        sx, sy, wx, wy, moved = self._drag_state
        if abs(event.y_root - sy) > 3 or abs(event.x_root - sx) > 3:
            moved = True
        ny = wy + (event.y_root - sy)
        self.root.geometry("+%d+%d" % (wx, ny))
        self._drag_state = (sx, sy, wx, wy, moved)

    def _pill_release(self, _event) -> None:
        state = self._drag_state
        self._drag_state = None
        if not state:
            return
        moved = state[4]
        if moved:
            self.store.ui["pill_y"] = self.root.winfo_y()
            self._schedule_save()
        else:
            self.set_collapsed(False)

    def _pill_menu(self, event) -> None:
        t = self.t
        menu = tk.Menu(self.root, tearoff=0, bg=t.bg, fg=t.fg,
                       activebackground=t.accent_fill, activeforeground=t.on_accent, bd=0)
        menu.add_command(label="展开", command=lambda: self.set_collapsed(False))
        menu.add_command(label="设置…", command=lambda: (self.set_collapsed(False), self.open_settings()))
        menu.add_separator()
        menu.add_command(label="退出", command=self.close)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _draw_pill(self) -> None:
        if not hasattr(self, "pill") or not self.pill.winfo_exists():
            return
        t = self.t
        canvas = self.pill
        canvas.configure(bg=t.bg)
        canvas.delete("all")
        w = canvas.winfo_width()
        h = canvas.winfo_height()
        if w <= 2 or h <= 2:
            return
        tasks = self.store.tasks(self.day)
        total = len(tasks)
        done = sum(1 for x in tasks if x.get("done"))

        canvas.create_text(w / 2, h * 0.40, text=APP_NAME, angle=90,
                           fill=t.sub, font=self.f_small)
        canvas.create_text(w / 2, h * 0.80, text=("%d/%d" % (done, total)) if total else "—",
                           angle=90, fill=t.accent, font=self.f_tiny)
        if total:
            top = h * 0.10
            bottom = h * 0.90
            used = top + (bottom - top) * (done / total)
            canvas.create_line(w - self.px(5), bottom, w - self.px(5), top,
                               width=self.px(2), fill=t.line, capstyle="round")
            if done:
                canvas.create_line(w - self.px(5), bottom, w - self.px(5), used,
                                   width=self.px(2), fill=t.accent_fill, capstyle="round")

    # -- 渲染 -----------------------------------------------------------
    def _day_label(self) -> str:
        today = datetime.date.today()
        return "%d月%d日  %s" % (today.month, today.day, WEEKDAYS[today.weekday()])

    def refresh(self) -> None:
        self.day = today_key()
        if hasattr(self, "date_lbl"):
            self.date_lbl.configure(text=self._day_label())
        if hasattr(self, "btn_pin"):
            self.btn_pin.configure(fg=self.t.accent if self.topmost else self.t.sub)
        self.render()
        self._update_carry()
        self._draw_pill()

    def render(self) -> None:
        self.cancel_edit()
        for child in self.inner.winfo_children():
            child.destroy()
        self._rows = []
        # 指示条会被上面的销毁带走，重建时要重新生成（拖拽排序用）
        self._indicator = tk.Frame(self.inner, bg=self.t.accent_fill, height=self.px(2))
        tasks = self.store.tasks(self.day)
        self._last_width = self.canvas.winfo_width()

        if not tasks:
            height = self.canvas.winfo_height()
            top = max(self.px(22), int((height - self.px(86)) / 2)) if height > 1 else self.px(44)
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
        if hasattr(self, "prog_count"):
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

    # -- 行交互：点击 / 拖动排序 ------------------------------------------
    def _row_press(self, event, record: TaskRow, index: int) -> None:
        self._press = {"record": record, "index": index,
                       "y": event.y_root, "moved": False}

    def _row_motion(self, event) -> None:
        if not self._press:
            return
        if abs(event.y_root - self._press["y"]) > self.px(4):
            self._press["moved"] = True
        if not self._press["moved"]:
            return
        target = self._target_index(event.y_root)
        self._show_indicator(target)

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
        """就地编辑：双击文字或右键「编辑」都会走这里，可以反复改。"""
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
                         bg=self.t.bg, fg=self.t.fg, insertbackground=self.t.fg,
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

    def _header_menu(self, event) -> None:
        self._list_menu(event)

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
        self.carry_bar.pack(side="top", fill="x", padx=self.px(14),
                            pady=(self.px(8), 0), before=self.list_wrap)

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

    # -- 输入框 ---------------------------------------------------------
    def _sync_hint(self) -> None:
        if not hasattr(self, "hint") or not self.hint.winfo_exists():
            return
        try:
            text = self.entry.get()
            focused = self.root.focus_get() is self.entry
        except Exception:
            return
        show = (not focused) and (text == "")
        if show:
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
        head.pack(side="top", fill="x", padx=self.px(14), pady=(self.px(10), self.px(6)))
        tk.Label(head, text="设置", bg=t.bg, fg=t.fg, font=self.f_title, anchor="w").pack(side="left")
        back = tk.Label(head, text="返回", bg=t.bg, fg=t.accent, font=self.f_btn,
                        cursor="hand2", padx=self.px(6))
        back.pack(side="right")
        back.bind("<Button-1>", lambda e: self.close_settings())
        back.bind("<Enter>", lambda e: back.configure(bg=t.hover))
        back.bind("<Leave>", lambda e: back.configure(bg=t.bg))

        body = tk.Frame(frame, bg=t.bg)
        body.pack(side="top", fill="both", expand=True, padx=self.px(14))

        # ---- 背景颜色 ----
        tk.Label(body, text="背景颜色", bg=t.bg, fg=t.sub, font=self.f_small,
                 anchor="w").pack(side="top", anchor="w")
        swatches = tk.Frame(body, bg=t.bg)
        swatches.pack(side="top", anchor="w", pady=(self.px(6), self.px(4)))
        for name, color in PRESETS:
            self._swatch(swatches, color, name == self._preset_name(self.t.bg))

        custom = tk.Label(swatches, text="自定义…", bg=t.bg, fg=t.accent, font=self.f_tiny,
                          cursor="hand2", padx=self.px(6), pady=self.px(3))
        custom.pack(side="left", padx=(self.px(4), 0))
        custom.bind("<Button-1>", lambda e: self._pick_color())

        # ---- 透明度 ----
        alpha_row = tk.Frame(body, bg=t.bg)
        alpha_row.pack(side="top", fill="x", pady=(self.px(8), 0))
        tk.Label(alpha_row, text="透明度", bg=t.bg, fg=t.sub, font=self.f_small,
                 anchor="w").pack(side="left")
        self.alpha_value = tk.Label(alpha_row, text="%d%%" % round(self.store.ui["alpha"] * 100),
                                    bg=t.bg, fg=t.sub, font=self.f_small, anchor="e")
        self.alpha_value.pack(side="right")

        self.alpha_slider = AlphaSlider(body, t, self.px, self.store.ui["alpha"],
                                        self._on_alpha_slider)
        self.alpha_slider.pack(side="top", fill="x", pady=(0, self.px(2)))

        # ---- 置顶 ----
        self.topmost_btn = tk.Label(body, text="窗口置顶：%s" % ("开" if self.topmost else "关"),
                                    bg=t.field, fg=t.fg, font=self.f_small, anchor="w",
                                    padx=self.px(10), pady=self.px(6), cursor="hand2")
        self.topmost_btn.pack(side="top", fill="x", pady=(self.px(8), 0))
        self.topmost_btn.bind("<Button-1>", lambda e: self.toggle_topmost())

        # ---- 数据位置（便于排查存到哪了） ----
        tk.Label(body, text="数据目录", bg=t.bg, fg=mix(t.bg, t.fg, 0.32),
                 font=self.f_tiny, anchor="w").pack(side="top", anchor="w",
                                                    pady=(self.px(12), self.px(2)))
        tk.Label(body, text=app_dir(), bg=t.bg, fg=mix(t.bg, t.fg, 0.32),
                 font=self.f_tiny, anchor="w", justify="left",
                 wraplength=self.px(300)).pack(side="top", anchor="w")

        # ---- 底部 ----
        foot = tk.Frame(frame, bg=t.bg)
        foot.pack(side="bottom", fill="x", padx=self.px(14), pady=self.px(10))
        quit_btn = tk.Label(foot, text="退出每日计划", bg=t.bg, fg=t.danger, font=self.f_small,
                            cursor="hand2", pady=self.px(4))
        quit_btn.pack(side="left")
        quit_btn.bind("<Button-1>", lambda e: self.close())
        tk.Label(foot, text="v" + VERSION, bg=t.bg, fg=mix(t.bg, t.fg, 0.32),
                 font=self.f_tiny).pack(side="right")

    def _preset_name(self, color: str) -> str:
        for name, value in PRESETS:
            if value.lower() == str(color).lower():
                return name
        return ""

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
        self.set_alpha(value)

    def _pick_color(self) -> None:
        try:
            _rgb, color = colorchooser.askcolor(color=self.t.bg, parent=self.root,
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
        self.alpha_scale = None
        self.topmost_btn = None

    # -- 滚动 -----------------------------------------------------------
    def _on_wheel(self, event) -> None:
        if self.collapsed or self.settings_open:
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
            self.root.after(20000, self._tick)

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
    """启动自检：`每日计划.exe --probe` 会打印环境并退出。"""
    import traceback as _tb
    info = [
        "version=%s" % VERSION,
        "frozen=%s" % bool(getattr(sys, "frozen", False)),
        "exe=%s" % sys.executable,
        "python=%s" % sys.version.split()[0],
        "appdata=%s" % os.environ.get("APPDATA"),
        "data=%s" % data_path(),
        "cwd=%s" % os.getcwd(),
    ]
    for line in info:
        print(line)
        log(line)
    enable_dpi_awareness()
    print("dpi awareness ok")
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
    # 诊断：同一目录下不同扩展名是否都能写（排查杀软拦截）
    for name in ("probe_a.log", "probe_b.txt", "probe_c.json", "probe_d.dat"):
        try:
            with open(os.path.join(app_dir(), name), "w", encoding="utf-8") as f:
                f.write("x")
            print("write ok  :", name)
        except Exception as error:
            print("write FAIL:", name, repr(error))


def main() -> None:
    log("--- start %s ---" % VERSION)
    enable_dpi_awareness()
    if not claim_single_instance():
        return
    root = tk.Tk()
    root.title(APP_NAME)
    app = DailyPlanApp(root)
    log("ui built")
    root.mainloop()
    log("--- exit ---")


if __name__ == "__main__":
    try:
        if "--probe" in sys.argv:
            probe()
        else:
            main()
    except BaseException:
        import traceback
        log("CRASH\n" + traceback.format_exc())
        raise
