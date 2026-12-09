# -*- coding: utf-8 -*-
"""挂件自测：在临时数据目录里跑一遍全部交互，并生成界面截图

用法：python tools/_selftest.py
产物：docs/preview.png、docs/settings.png、docs/pill-a|b|c.png
"""

import datetime
import importlib.util
import json
import os
import tempfile
import tkinter as tk
from tkinter import messagebox

from PIL import ImageGrab

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.join(ROOT, "daily_plan.pyw")
SHOTS = os.path.join(ROOT, "docs")

results = []


def check(name, ok, extra=""):
    results.append((name, ok, extra))
    print(("PASS " if ok else "FAIL ") + name + ((" :: " + str(extra)) if extra else ""))


def load_module():
    spec = importlib.util.spec_from_file_location("dpw", APP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def shot(root, name, pad=6):
    try:
        root.update_idletasks()
        root.update()
        x, y = root.winfo_rootx(), root.winfo_rooty()
        w, h = root.winfo_width(), root.winfo_height()
        img = ImageGrab.grab(bbox=(x - pad, y - pad, x + w + pad, y + h + pad))
        os.makedirs(SHOTS, exist_ok=True)
        img.save(os.path.join(SHOTS, name))
        print("shot:", name, (w, h))
    except Exception as error:
        print("shot failed:", name, error)


def main():
    tmp = tempfile.mkdtemp(prefix="dptest-")
    os.environ["APPDATA"] = tmp
    folder = os.path.join(tmp, "DailyPlan")
    os.makedirs(folder, exist_ok=True)

    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    with open(os.path.join(folder, "plan.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 3,
                   "days": {yesterday: [
                       {"id": "y1", "text": "昨天没做完的事", "done": False},
                       {"id": "y2", "text": "昨天已经做完的事", "done": True}]},
                   "ui": {}, "window": {}}, f, ensure_ascii=False)

    mod = load_module()
    messagebox.askyesno = lambda *a, **k: True
    mod.enable_dpi_awareness()
    root = tk.Tk()
    root.title(mod.APP_NAME)
    app = mod.DailyPlanApp(root)
    root.update()

    def step_carry():
        check("顺延提示出现", app.carry_bar.winfo_ismapped())
        app.carry_over()
        check("顺延纳入昨天未完成项", len(app.store.tasks(app.day)) == 1,
              [t["text"] for t in app.store.tasks(app.day)])

    def step_add():
        app.entry.delete(0, "end")
        root.focus_set()
        root.update()
        check("提示浮层显示", app.hint.winfo_ismapped())
        check("输入框内容为空（不再是提示语）", app.entry.get() == "", repr(app.entry.get()))

        for text in ["写完本周周报", "读 30 分钟书", "下午三点产品评审"]:
            app.entry.delete(0, "end")
            app.entry.insert(0, text)
            app.add_from_entry()
        texts = [t["text"] for t in app.store.tasks(app.day)]
        check("添加三条计划", len(texts) == 4, texts)
        check("提示语没有混进计划", all(mod.HINT not in t for t in texts))

    def step_edit():
        tasks = app.store.tasks(app.day)
        app._do_toggle(tasks[1])
        root.update()
        check("勾选生效", app.store.tasks(app.day)[1].get("done") is True)

        first = app.store.tasks(app.day)[0]
        app.start_edit(first)
        root.update()
        check("第一次编辑进入编辑态", app._edit is not None)
        app._edit["entry"].delete(0, "end")
        app._edit["entry"].insert(0, "周报改成第二版")
        app.commit_edit()
        root.update()

        again = app.store.tasks(app.day)[0]
        app.start_edit(again)
        root.update()
        check("第二次编辑仍可进入", app._edit is not None)
        app._edit["entry"].delete(0, "end")
        app._edit["entry"].insert(0, "周报最终版")
        app.commit_edit()
        root.update()
        check("可以反复修改", app.store.tasks(app.day)[0]["text"] == "周报最终版",
              app.store.tasks(app.day)[0]["text"])

        order_before = [t["text"] for t in app.store.tasks(app.day)]
        app.move_task(app.store.tasks(app.day)[0], 1)
        check("右键下移改变顺序", [t["text"] for t in app.store.tasks(app.day)] != order_before)
        app.move_task(app.store.tasks(app.day)[1], -1)
        check("右键上移还原顺序",
              [t["text"] for t in app.store.tasks(app.day)] == order_before)

    def step_layout():
        app.root.geometry("%dx%d" % (app.px(260), app.px(215)))
        root.update()
        check("缩小后输入框仍在", app.footer.winfo_ismapped() and app.entry.winfo_width() > 20,
              "entry_w=%s" % app.entry.winfo_width())
        app.root.geometry("%dx%d" % (app.px(250), app.px(mod.MIN_H)))
        root.update()
        check("最小尺寸下输入框仍在", app.footer.winfo_ismapped(),
              "h=%s" % root.winfo_height())
        app.root.geometry("%dx%d+%d+%d" % (app.px(320), app.px(470), app.px(200), app.px(160)))
        root.update()
        app.render()
        root.update()

    def step_round():
        # 圆角：窗口用色键镂空，四角是透明的
        key = app.root.attributes("-transparentcolor")
        check("窗口色键已设置（圆角镂空）", str(key).lower() == mod.KEY_COLOR, key)
        check("卡片刻度已生成", len(app.bg_canvas.find_all()) >= 1,
              len(app.bg_canvas.find_all()))

    def step_theme():
        app.set_bg("#2b2d31")
        root.update()
        check("深色底自动切浅色字", app.t.dark and app.t.fg == "#f2f3f6", app.t.fg)

        base = app.store.ui["bg"]
        app.set_alpha(0.6, commit=True)
        root.update()
        check("窗口本身不透明（文字不受影响）",
              abs(float(app.root.attributes("-alpha")) - 1.0) < 0.01,
              app.root.attributes("-alpha"))
        check("卡片底色已按桌面混合", app.t.bg != base, "%s -> %s" % (base, app.t.bg))

        app.set_alpha(1.0, commit=True)
        root.update()
        check("透明度回到 100% 时还原纯色", app.t.bg == base, app.t.bg)

        app.open_settings()
        root.update()
        shot(root, "settings.png")
        app.close_settings()

        app.set_bg("#fbf4e4")
        root.update()
        check("切回浅色底", (not app.t.dark) and app.store.ui["bg"] == "#fbf4e4",
              app.store.ui["bg"])

    def step_pills():
        app.set_collapsed(True)
        root.update()
        w, h = root.winfo_width(), root.winfo_height()
        expect_w, expect_h = app._pill_size()
        check("收起为方卡且尺寸正确",
              abs(w - expect_w) <= 2 and abs(h - expect_h) <= 2,
              "%s vs %s" % ((w, h), (expect_w, expect_h)))
        shot(root, "pill.png")
        app.set_collapsed(False)
        root.update()
        check("展开后输入框回来", app.footer.winfo_ismapped())

    def step_grip():
        # 缩放手柄必须落在输入框右边之外，不能压住输入框
        root.update()
        grip_left = app.grip.winfo_rootx()
        entry_right = app.entry.winfo_rootx() + app.entry.winfo_width()
        check("缩放手柄不遮挡输入框", grip_left >= entry_right,
              "grip=%s entry_right=%s" % (grip_left, entry_right))

    def step_shots():
        app.set_collapsed(False)
        app.root.geometry("%dx%d+%d+%d" % (app.px(320), app.px(470), app.px(180), app.px(140)))
        root.update()
        app.render()
        for record in app._rows:
            for widget in (record.frame, record.box, record.label, record.close):
                try:
                    widget.configure(bg=app.t.bg)
                except Exception:
                    pass
        root.update()
        shot(root, "preview.png")

    def finish():
        with open(app.store.path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        check("已写入磁盘", "ui" in saved and "days" in saved, list(saved.keys()))
        root.destroy()
        bad = [r for r in results if not r[1]]
        print("\nSELFTEST " + ("OK" if not bad else "FAILED %d" % len(bad)))
        print("temp:", tmp)

    root.after(300, step_carry)
    root.after(700, step_add)
    root.after(1100, step_edit)
    root.after(1600, step_layout)
    root.after(2100, step_round)
    root.after(2500, step_theme)
    root.after(3100, step_pills)
    root.after(3500, step_grip)
    root.after(3900, step_shots)
    root.after(4400, finish)
    root.mainloop()


if __name__ == "__main__":
    main()
