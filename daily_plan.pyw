# -*- coding: utf-8 -*-
"""
每日计划 - Windows 桌面小挂件
双击「启动每日计划.vbs」运行；数据保存在 %APPDATA%\\DailyPlan\\plan.json
"""

from __future__ import annotations

import ctypes
import datetime
import json
import os
import sys
import uuid
import tkinter as tk
from tkinter import font as tkfont

APP_NAME = "每日计划"
MUTEX_NAME = "Local\\DailyPlanWidget.v1"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
PLACEHOLDER = "添加今天的计划，按回车保存"

# 配色（浅色卡片风格）
C_BG = "#ffffff"
C_HEAD = "#fafafb"
C_LINE = "#ececf0"
C_TXT = "#1f2328"
C_SUB = "#8a8f98"
C_ACCENT = "#4f46e5"
C_HOVER = "#f6f7f9"
C_DONE = "#a8adb5"
C_FIELD = "#f5f6f8"
C_DANGER = "#e5484d"
C_CARRY_BG = "#eef0ff"

FONT_UI = "Microsoft YaHei UI"


# --------------------------------------------------------------------------
# 单实例
# --------------------------------------------------------------------------
def claim_single_instance() -> bool:
    """已有实例时把它叫到前面并返回 False；否则返回 True。

    只有真的找到并激活了旧窗口才让出启动权——找不到窗口就宁可多开一个，
    也不要因为残留的互斥体让程序「静默不启动」。
    """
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


# --------------------------------------------------------------------------
# 存档
# --------------------------------------------------------------------------
def app_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "DailyPlan")
    os.makedirs(folder, exist_ok=True)
    return folder


def log(message: str) -> None:
    """轻量日志：出错时用户能把这段发出来。"""
    try:
        with open(os.path.join(app_dir(), "app.log"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message))
    except Exception:
        pass


def data_path() -> str:
    return os.path.join(app_dir(), "plan.json")


def today_key() -> str:
    return datetime.date.today().isoformat()


class Store:
    def __init__(self) -> None:
        self.path = data_path()
        self.days: dict[str, list[dict]] = {}
        self.window: dict = {}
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
        win = raw.get("window")
        if isinstance(win, dict):
            self.window = win

    def save(self) -> None:
        payload = {"version": 1, "days": self.days, "window": self.window}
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


# --------------------------------------------------------------------------
# 挂件
# --------------------------------------------------------------------------
class DailyPlanApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.store = Store()
        self.day = today_key()
        self.collapsed = bool(self.store.window.get("collapsed", False))
        self.topmost = bool(self.store.window.get("topmost", True))
        self._pending_click = None
        self._drag_state = None
        self._resize_state = None
        self._edit_entry = None
        self._save_job = None
        self._render_job = None
        self._last_width = 0

        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self._make_fonts()
        self._build_ui()
        self._apply_geometry()
        self.root.attributes("-topmost", self.topmost)
        self.refresh()
        self.root.after(150, self._initial_focus_tick)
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
        self.f_btn = tkfont.Font(family=FONT_UI, size=-p(12))
        self.f_entry = tkfont.Font(family=FONT_UI, size=-p(13))

    # -- 界面 -----------------------------------------------------------
    def _build_ui(self) -> None:
        root = self.root
        root.configure(bg=C_LINE)
        root.overrideredirect(True)

        self.shell = tk.Frame(root, bg=C_BG)
        self.shell.pack(side="top", fill="both", expand=True, padx=1, pady=1)

        self.header = tk.Frame(self.shell, bg=C_HEAD)
        self.header.pack(side="top", fill="x")

        head_left = tk.Frame(self.header, bg=C_HEAD)
        head_left.pack(side="left", fill="x", expand=True, padx=(self.px(14), 0), pady=self.px(9))

        self.title_lbl = tk.Label(head_left, text=APP_NAME, bg=C_HEAD, fg=C_TXT,
                                  font=self.f_title, anchor="w")
        self.title_lbl.pack(side="top", anchor="w")
        self.date_lbl = tk.Label(head_left, text="", bg=C_HEAD, fg=C_SUB,
                                 font=self.f_date, anchor="w")
        self.date_lbl.pack(side="top", anchor="w", pady=(self.px(1), 0))

        head_right = tk.Frame(self.header, bg=C_HEAD)
        head_right.pack(side="right", padx=(0, self.px(10)), pady=(self.px(9), 0))

        self.pin_btn = tk.Label(head_right, text="置顶", bg=C_HEAD, fg=C_SUB,
                                font=self.f_btn, cursor="hand2", padx=self.px(5), pady=self.px(2))
        self.pin_btn.pack(side="left")
        self.fold_btn = tk.Label(head_right, text="收起", bg=C_HEAD, fg=C_SUB,
                                 font=self.f_btn, cursor="hand2", padx=self.px(5), pady=self.px(2))
        self.fold_btn.pack(side="left")
        self.close_btn = tk.Label(head_right, text="\u2715", bg=C_HEAD, fg=C_SUB,
                                  font=self.f_btn, cursor="hand2", padx=self.px(5), pady=self.px(2))
        self.close_btn.pack(side="left")

        for w in (self.header, head_left, self.title_lbl, self.date_lbl):
            w.bind("<Button-1>", self._drag_press)
            w.bind("<B1-Motion>", self._drag_motion)
            w.bind("<ButtonRelease-1>", self._drag_release)

        self.close_btn.bind("<Button-1>", lambda e: self.close())
        self.close_btn.bind("<Enter>", lambda e: self.close_btn.configure(fg=C_DANGER, bg=C_HOVER))
        self.close_btn.bind("<Leave>", lambda e: self.close_btn.configure(fg=C_SUB, bg=C_HEAD))
        self.fold_btn.bind("<Button-1>", lambda e: self.set_collapsed(not self.collapsed))
        self.fold_btn.bind("<Enter>", lambda e: self.fold_btn.configure(bg=C_HOVER))
        self.fold_btn.bind("<Leave>", lambda e: self.fold_btn.configure(bg=C_HEAD))
        self.pin_btn.bind("<Button-1>", lambda e: self.toggle_topmost())
        self.pin_btn.bind("<Enter>", lambda e: self.pin_btn.configure(bg=C_HOVER))
        self.pin_btn.bind("<Leave>", lambda e: self.pin_btn.configure(bg=C_HEAD))

        self.header_line = tk.Frame(self.shell, bg=C_LINE, height=1)
        self.header_line.pack(side="top", fill="x")

        # ---- 主体 ----
        self.body = tk.Frame(self.shell, bg=C_BG)
        self.body.pack(side="top", fill="both", expand=True)

        self.prog_area = tk.Frame(self.body, bg=C_BG)
        self.prog_area.pack(side="top", fill="x", padx=self.px(14), pady=(self.px(11), self.px(4)))
        self.prog_label = tk.Label(self.prog_area, text="今日进度", bg=C_BG, fg=C_SUB,
                                   font=self.f_small, anchor="w")
        self.prog_label.pack(side="left")
        self.prog_count = tk.Label(self.prog_area, text="", bg=C_BG, fg=C_SUB,
                                   font=self.f_small, anchor="e")
        self.prog_count.pack(side="right")

        self.prog_canvas = tk.Canvas(self.body, bg=C_BG, height=self.px(6),
                                     highlightthickness=0, bd=0)
        self.prog_canvas.pack(side="top", fill="x", padx=self.px(14))
        self.prog_canvas.bind("<Configure>", lambda e: self._draw_progress())

        # 顺延提示条
        self.carry_bar = tk.Frame(self.body, bg=C_CARRY_BG)
        self.carry_lbl = tk.Label(self.carry_bar, text="", bg=C_CARRY_BG, fg=C_ACCENT,
                                  font=self.f_small, anchor="w")
        self.carry_lbl.pack(side="left", padx=(self.px(10), self.px(4)), pady=self.px(5))
        self.carry_dismiss = tk.Label(self.carry_bar, text="\u2715", bg=C_CARRY_BG, fg=C_SUB,
                                      font=self.f_small, cursor="hand2")
        self.carry_dismiss.pack(side="right", padx=(0, self.px(9)))
        self.carry_btn = tk.Label(self.carry_bar, text="一键顺延", bg=C_ACCENT, fg="#ffffff",
                                  font=self.f_small, cursor="hand2",
                                  padx=self.px(8), pady=self.px(1))
        self.carry_btn.pack(side="right", padx=(0, self.px(8)), pady=self.px(4))
        self.carry_btn.bind("<Button-1>", lambda e: self.carry_over())
        self.carry_dismiss.bind("<Button-1>", lambda e: self.dismiss_carry())

        # 列表
        self.list_wrap = tk.Frame(self.body, bg=C_BG)
        self.list_wrap.pack(side="top", fill="both", expand=True, pady=(self.px(6), 0))
        self.canvas = tk.Canvas(self.list_wrap, bg=C_BG, highlightthickness=0, bd=0,
                                yscrollincrement=self.px(24))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=C_BG)
        self._inner_window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        # 底部输入
        self.footer = tk.Frame(self.body, bg=C_BG)
        self.footer.pack(side="bottom", fill="x", padx=self.px(14), pady=self.px(12))
        self.field = tk.Frame(self.footer, bg=C_FIELD)
        self.field.pack(side="left", fill="x", expand=True)
        self.entry = tk.Entry(self.field, bg=C_FIELD, fg=C_SUB, font=self.f_entry,
                              bd=0, relief="flat", highlightthickness=0,
                              insertbackground=C_TXT)
        self.entry.pack(side="left", fill="x", expand=True,
                        padx=(self.px(10), 0), pady=self.px(7))
        self.entry.insert(0, PLACEHOLDER)
        self._placeholder_on = True
        self.entry.bind("<FocusIn>", self._entry_focus_in)
        self.entry.bind("<FocusOut>", self._entry_focus_out)
        self.entry.bind("<Return>", lambda e: self.add_from_entry())
        self.entry.bind("<Escape>", lambda e: self.root.focus_set())
        self.add_btn = tk.Label(self.field, text="\uff0b", bg=C_FIELD, fg=C_ACCENT,
                                font=self.f_entry, cursor="hand2", padx=self.px(8))
        self.add_btn.pack(side="right", fill="y")
        self.add_btn.bind("<Button-1>", lambda e: self.add_from_entry())

        # 缩放手柄
        self.grip = tk.Label(self.shell, text="\u25e2", bg=C_BG, fg="#d7dae0", font=self.f_small,
                             cursor="size_nw_se")
        self.grip.place(relx=1.0, rely=1.0, anchor="se", x=-self.px(4), y=-self.px(3))
        self.grip.bind("<Button-1>", self._resize_press)
        self.grip.bind("<B1-Motion>", self._resize_motion)
        self.grip.bind("<ButtonRelease-1>", self._resize_release)

        self.root.bind("<Configure>", self._on_root_configure)
        self.root.bind_all("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-3>", self._list_menu)
        self.header.bind("<Button-3>", self._header_menu)

        self._build_menus()

    def _build_menus(self) -> None:
        self.list_menu = tk.Menu(self.root, tearoff=0)
        self.list_menu.add_command(label="清除已完成的计划", command=self.clear_done)
        self.list_menu.add_separator()
        self.list_menu.add_command(label="清空今天的计划", command=self.clear_today)

        self.header_menu = tk.Menu(self.root, tearoff=0)
        self.header_menu.add_command(label="置顶 / 取消置顶", command=self.toggle_topmost)
        self.header_menu.add_command(label="收起 / 展开", command=lambda: self.set_collapsed(not self.collapsed))
        self.header_menu.add_separator()
        self.header_menu.add_command(label="退出", command=self.close)

    # -- 几何 -----------------------------------------------------------
    def _apply_geometry(self) -> None:
        vx, vy, vw, vh = virtual_screen()
        w = int(self.store.window.get("w") or self.px(320))
        h = int(self.store.window.get("h") or self.px(470))
        w = max(self.px(250), w)
        h = max(self.px(180), h)
        x = self.store.window.get("x")
        y = self.store.window.get("y")
        if x is None or y is None or not (vx - 40 < x < vx + vw - 80 and vy - 20 < y < vy + vh - 60):
            x = vx + vw - w - self.px(56)
            y = vy + self.px(96)
        self.root.geometry(f"{w}x{h}+{int(x)}+{int(y)}")
        self.root.update_idletasks()
        if self.collapsed:
            self.root.after(30, lambda: self.set_collapsed(True, animate=False))

    def _on_root_configure(self, event) -> None:
        if event.widget is not self.root:
            return
        self._remember_geometry()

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

    # -- 拖动 -----------------------------------------------------------
    def _drag_press(self, event) -> None:
        self._drag_state = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _drag_motion(self, event) -> None:
        if not self._drag_state:
            return
        sx, sy, wx, wy = self._drag_state
        self.root.geometry(f"+{wx + (event.x_root - sx)}+{wy + (event.y_root - sy)}")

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
        w = max(self.px(250), sw + (event.x_root - sx))
        h = max(self.px(180), sh + (event.y_root - sy))
        self.root.geometry(f"{w}x{h}")

    def _resize_release(self, _event) -> None:
        if self._resize_state:
            self._resize_state = None
            self._remember_geometry()
            self.render()

    # -- 置顶 / 收起 -----------------------------------------------------
    def toggle_topmost(self) -> None:
        self.topmost = not self.topmost
        self.root.attributes("-topmost", self.topmost)
        self.store.window["topmost"] = self.topmost
        self._schedule_save()
        self.pin_btn.configure(fg=C_ACCENT if self.topmost else C_SUB)

    def set_collapsed(self, value: bool, animate: bool = True) -> None:
        self.collapsed = bool(value)
        self.store.window["collapsed"] = self.collapsed
        self._schedule_save()
        if self.collapsed:
            self._remember_geometry()
            self.body.pack_forget()
            self.header_line.pack_forget()
            self.grip.place_forget()
            self.date_lbl.pack_forget()
            self.fold_btn.configure(text="展开")
            height = self.header.winfo_reqheight() or self.px(42)
            w = self.root.winfo_width() or self.px(320)
            self.root.geometry(f"{w}x{height}")
        else:
            self.body.pack(side="top", fill="both", expand=True)
            self.header_line.pack(side="top", fill="x")
            self.date_lbl.pack(side="top", anchor="w", pady=(self.px(1), 0))
            self.grip.place(relx=1.0, rely=1.0, anchor="se", x=-self.px(4), y=-self.px(3))
            self.fold_btn.configure(text="收起")
            w = int(self.store.window.get("w") or self.px(320))
            h = int(self.store.window.get("h") or self.px(470))
            self.root.geometry(f"{w}x{h}")
        if not animate:
            self.root.update_idletasks()

    # -- 渲染 -----------------------------------------------------------
    def _day_label(self) -> str:
        today = datetime.date.today()
        return f"{today.month}月{today.day}日  {WEEKDAYS[today.weekday()]}"

    def refresh(self) -> None:
        self.day = today_key()
        self.date_lbl.configure(text=self._day_label())
        self.pin_btn.configure(fg=C_ACCENT if self.topmost else C_SUB)
        self.render()
        self._update_carry()

    def render(self) -> None:
        for child in self.inner.winfo_children():
            child.destroy()
        self._edit_entry = None
        tasks = self.store.tasks(self.day)
        self._last_width = self.canvas.winfo_width()

        if not tasks:
            holder = tk.Frame(self.inner, bg=C_BG)
            height = self.canvas.winfo_height()
            top = max(self.px(26), int((height - self.px(86)) / 2)) if height > 1 else self.px(48)
            holder.pack(fill="both", expand=True, pady=(top, 0))
            tk.Label(holder, text="今天还没有计划", bg=C_BG, fg=C_SUB,
                     font=self.f_task).pack()
            tk.Label(holder, text="在下面输入框里写一条，按回车即可保存", bg=C_BG, fg="#b9bdc5",
                     font=self.f_small).pack(pady=(self.px(6), 0))
        else:
            for task in tasks:
                self._build_row(task)

        self._update_progress(tasks)
        self.inner.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _wrap_width(self) -> int:
        width = self.canvas.winfo_width()
        if width <= 1:
            width = self.root.winfo_width() - self.px(28)
        return max(self.px(120), width - self.px(104))

    def _build_row(self, task: dict) -> None:
        done = bool(task.get("done"))
        row = tk.Frame(self.inner, bg=C_BG)
        row.pack(fill="x", padx=self.px(8))

        box = tk.Canvas(row, width=self.px(18), height=self.px(18), bg=C_BG,
                        highlightthickness=0, bd=0, cursor="hand2")
        box.pack(side="left", padx=(self.px(6), self.px(8)), pady=self.px(8))
        self._draw_check(box, done)

        label = tk.Label(row, text=task["text"], bg=C_BG,
                         fg=C_DONE if done else C_TXT,
                         font=self.f_done if done else self.f_task,
                         anchor="w", justify="left", cursor="hand2",
                         wraplength=self._wrap_width())
        label.pack(side="left", fill="x", expand=True, pady=self.px(7))

        close = tk.Label(row, text="\u2715", bg=C_BG, fg="#d3d7de", font=self.f_btn,
                         cursor="hand2", padx=self.px(6))
        close.pack(side="right", padx=(self.px(2), self.px(4)))

        highlight = [row, box, label, close]

        def enter(_e=None):
            for w in highlight:
                try:
                    w.configure(bg=C_HOVER)
                except Exception:
                    pass
            close.configure(fg=C_SUB)

        def leave(_e=None):
            for w in highlight:
                try:
                    w.configure(bg=C_BG)
                except Exception:
                    pass
            close.configure(fg="#d3d7de")

        for w in (row, box, label, close):
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)

        box.bind("<Button-1>", lambda e: self._click_toggle(task))
        label.bind("<Button-1>", lambda e: self._click_toggle(task))
        label.bind("<Double-Button-1>", lambda e: self._start_edit(task, row, label))
        close.bind("<Button-1>", lambda e: self.delete_task(task))

    def _draw_check(self, canvas: tk.Canvas, done: bool) -> None:
        canvas.delete("all")
        size = self.px(18)
        pad = self.px(2)
        if done:
            canvas.create_oval(pad, pad, size - pad, size - pad, fill=C_ACCENT, outline=C_ACCENT)
            canvas.create_line(self.px(5.4), self.px(9.2), self.px(8.2), self.px(12),
                               self.px(12.8), self.px(6.2),
                               fill="#ffffff", width=max(1, self.px(1.8)),
                               capstyle="round", joinstyle="round")
        else:
            canvas.create_oval(pad, pad, size - pad, size - pad,
                               fill=C_BG, outline="#c6cad2", width=max(1, self.px(1.4)))

    def _update_progress(self, tasks: list[dict]) -> None:
        total = len(tasks)
        done = sum(1 for t in tasks if t.get("done"))
        self.prog_count.configure(text=f"{done} / {total}" if total else "—")
        self._draw_progress(done, total)

    def _draw_progress(self, done: int | None = None, total: int | None = None) -> None:
        if done is None or total is None:
            tasks = self.store.tasks(self.day)
            total = len(tasks)
            done = sum(1 for t in tasks if t.get("done"))
        canvas = self.prog_canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 2 or height <= 1:
            return
        radius = height / 2.0
        canvas.create_line(radius, height / 2, width - radius, height / 2,
                           width=height, capstyle="round", fill=C_LINE)
        if total:
            end = radius + (width - 2 * radius) * (done / total)
            if end > radius + 0.7:
                canvas.create_line(radius, height / 2, end, height / 2,
                                   width=height, capstyle="round", fill=C_ACCENT)

    def _on_inner_configure(self, _event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self._inner_window, width=event.width)
        if abs(event.width - self._last_width) > self.px(12):
            if self._render_job:
                try:
                    self.root.after_cancel(self._render_job)
                except Exception:
                    pass
            self._render_job = self.root.after(140, self.render)

    # -- 顺延 -----------------------------------------------------------
    def _update_carry(self) -> None:
        dismissed = self.store.window.get("carry_dismissed") == self.day
        carried = self.store.window.get("carried") == self.day
        if dismissed or carried:
            self.carry_bar.pack_forget()
            return
        source, left = self.store.unfinished_before(self.day)
        if not left:
            self.carry_bar.pack_forget()
            return
        when = "昨天" if source == (datetime.date.today() - datetime.timedelta(days=1)).isoformat() else source[5:].replace("-", "/")
        self.carry_lbl.configure(text=f"{when}还有 {len(left)} 项没完成")
        self.carry_bar.pack(side="top", fill="x", padx=self.px(14), pady=(self.px(8), 0), before=self.list_wrap)

    def carry_over(self) -> None:
        source, left = self.store.unfinished_before(self.day)
        for task in left:
            self.store.days.setdefault(self.day, []).append(
                {"id": uuid.uuid4().hex[:12], "text": task["text"], "done": False})
        self.store.window["carried"] = self.day
        self.store.save()
        self.carry_bar.pack_forget()
        self.render()
        self._scroll_to_end()

    def dismiss_carry(self) -> None:
        self.store.window["carry_dismissed"] = self.day
        self.store.save()
        self.carry_bar.pack_forget()

    # -- 任务操作 ---------------------------------------------------------
    def _scroll_to_end(self) -> None:
        self.inner.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(1.0)

    def _click_toggle(self, task: dict) -> None:
        if self._pending_click:
            try:
                self.root.after_cancel(self._pending_click)
            except Exception:
                pass
        self._pending_click = self.root.after(180, lambda: self._do_toggle(task))

    def _do_toggle(self, task: dict) -> None:
        self._pending_click = None
        self.store.toggle(self.day, task.get("id"))
        self.store.save()
        self.render()

    def delete_task(self, task: dict) -> None:
        self.store.delete(self.day, task.get("id"))
        self.store.save()
        self.render()
        self._update_carry()

    def clear_done(self) -> None:
        self.store.clear_done(self.day)
        self.store.save()
        self.render()

    def clear_today(self) -> None:
        if not self.store.tasks(self.day):
            return
        if self._confirm("清空今天所有的计划？"):
            self.store.days[self.day] = []
            self.store.save()
            self.render()

    def _confirm(self, text: str) -> bool:
        try:
            from tkinter import messagebox
            return bool(messagebox.askyesno(APP_NAME, text, parent=self.root))
        except Exception:
            return False

    def _list_menu(self, event) -> None:
        try:
            self.list_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.list_menu.grab_release()

    def _header_menu(self, event) -> None:
        try:
            self.header_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.header_menu.grab_release()

    # -- 编辑 -----------------------------------------------------------
    def _start_edit(self, task: dict, row: tk.Frame, label: tk.Label) -> None:
        if self._pending_click:
            try:
                self.root.after_cancel(self._pending_click)
            except Exception:
                pass
            self._pending_click = None
        if self._edit_entry is not None:
            return
        label.pack_forget()
        entry = tk.Entry(row, font=self.f_task, bd=0, relief="flat", bg="#ffffff",
                         fg=C_TXT, insertbackground=C_TXT, highlightthickness=1,
                         highlightbackground=C_ACCENT, highlightcolor=C_ACCENT)
        entry.pack(side="left", fill="x", expand=True, pady=self.px(4), padx=(0, self.px(4)))
        entry.insert(0, task.get("text", ""))
        entry.select_range(0, "end")
        entry.focus_set()
        self._edit_entry = entry

        state = {"done": False}

        def commit(_e=None):
            if state["done"]:
                return
            state["done"] = True
            text = entry.get().strip()
            self._edit_entry = None
            if text and text != task.get("text"):
                self.store.rename(self.day, task.get("id"), text)
                self.store.save()
            self.render()

        def cancel(_e=None):
            if state["done"]:
                return
            state["done"] = True
            self._edit_entry = None
            self.render()

        entry.bind("<Return>", commit)
        entry.bind("<Escape>", cancel)
        entry.bind("<FocusOut>", commit)

    # -- 输入框 ---------------------------------------------------------
    def _entry_focus_in(self, _event) -> None:
        if self._placeholder_on:
            self._placeholder_on = False
            self.entry.delete(0, "end")
            self.entry.configure(fg=C_TXT)

    def _entry_focus_out(self, _event) -> None:
        if not self.entry.get().strip():
            self._placeholder_on = True
            self.entry.delete(0, "end")
            self.entry.insert(0, PLACEHOLDER)
            self.entry.configure(fg=C_SUB)

    def add_from_entry(self) -> None:
        text = "" if self._placeholder_on else self.entry.get().strip()
        if not text:
            self.entry.focus_set()
            return
        self.store.add(self.day, text)
        self.store.save()
        self.entry.delete(0, "end")
        self.entry.insert(0, PLACEHOLDER)
        self._placeholder_on = True
        self.entry.configure(fg=C_SUB)
        self.render()
        self._scroll_to_end()
        self._update_carry()

    # -- 滚动 -----------------------------------------------------------
    def _on_wheel(self, event) -> None:
        if self.collapsed:
            return
        first, last = self.canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return
        step = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(step * 2, "units")

    # -- 定时 -----------------------------------------------------------
    def _tick(self) -> None:
        try:
            if today_key() != self.day:
                self.refresh()
                self._scroll_to_end()
        finally:
            self.root.after(20000, self._tick)

    def _initial_focus_tick(self) -> None:
        try:
            self.root.focus_force()
        except Exception:
            pass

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


def probe() -> None:
    """启动自检：`每日计划.exe --probe` 会打印环境并退出，用来排查打包后的问题。"""
    import traceback as _tb
    info = [
        "frozen=%s" % bool(getattr(sys, "frozen", False)),
        "exe=%s" % sys.executable,
        "python=%s" % sys.version.split()[0],
        "stdout_is_none=%s" % (sys.stdout is None),
        "appdata=%s" % os.environ.get("APPDATA"),
        "data=%s" % data_path(),
        "cwd=%s" % os.getcwd(),
    ]
    for line in info:
        print(line)
        log(line)
    enable_dpi_awareness()
    print("dpi awareness ok")
    log("dpi awareness ok")
    print("single_instance=%s" % claim_single_instance())
    log("single_instance checked")
    try:
        root = tk.Tk()
        root.withdraw()
        root.update()
        root.destroy()
        print("tkinter ok")
        log("tkinter ok")
    except Exception:
        text = "tkinter FAILED\n" + _tb.format_exc()
        print(text)
        log(text)
    print("probe done")
    log("probe done")


def main() -> None:
    log("--- start ---")
    enable_dpi_awareness()
    log("dpi awareness ok")
    if not claim_single_instance():
        return
    log("single instance ok")
    root = tk.Tk()
    root.title(APP_NAME)
    log("tk created")
    DailyPlanApp(root)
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
