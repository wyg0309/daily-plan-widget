# -*- coding: utf-8 -*-
"""挂件自测：在临时数据目录里跑一遍全部交互，并生成界面截图

用法：python tools/_selftest.py
产物：docs/preview.png（正常态）、docs/settings.png（设置面板）、docs/collapsed.png（贴边收起）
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


def shot(root, name):
    try:
        root.update_idletasks()
        root.update()
        x, y = root.winfo_rootx(), root.winfo_rooty()
        w, h = root.winfo_width(), root.winfo_height()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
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
        json.dump({"version": 2,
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

    state = {}

    def step_carry():
        check("顺延提示出现", app.carry_bar.winfo_ismapped())
        app.carry_over()
        check("顺延纳入昨天未完成项", len(app.store.tasks(app.day)) == 1,
              [t["text"] for t in app.store.tasks(app.day)])

    def step_add():
        # 需求 3：提示语是浮层，输入框本身必须是空的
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

        # 需求 4：已添加的计划可以反复修改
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

        # 需求 5：调节顺序
        order_before = [t["text"] for t in app.store.tasks(app.day)]
        app.move_task(app.store.tasks(app.day)[0], 1)
        order_after = [t["text"] for t in app.store.tasks(app.day)]
        check("右键下移改变顺序", order_before != order_after,
              "%s -> %s" % (order_before, order_after))
        app.move_task(app.store.tasks(app.day)[1], -1)
        check("右键上移还原顺序", [t["text"] for t in app.store.tasks(app.day)] == order_before)

        # 拖动排序走的是同一个 store.move
        app.store.move(app.day, 0, 99)
        check("拖到末尾有效", [t["text"] for t in app.store.tasks(app.day)][-1] == order_before[0],
              [t["text"] for t in app.store.tasks(app.day)])
        app.store.move(app.day, len(app.store.tasks(app.day)) - 1, 0)
        app.render()

    def step_layout():
        # 需求 7：窗口变小时输入框不能消失
        app.root.geometry("%dx%d" % (app.px(260), app.px(215)))
        root.update()
        check("缩小后输入框仍在", app.footer.winfo_ismapped() and app.entry.winfo_width() > 20,
              "footer=%s entry_w=%s" % (app.footer.winfo_ismapped(), app.entry.winfo_width()))
        app.root.geometry("%dx%d" % (app.px(250), app.px(140)))
        root.update()
        check("极端缩小也不丢输入框", app.footer.winfo_ismapped(),
              "h=%s" % root.winfo_height())

        app.root.geometry("%dx%d+%d+%d" % (app.px(320), app.px(470), app.px(200), app.px(160)))
        root.update()
        app.render()
        root.update()

    def step_theme():
        # 需求 1：背景颜色 + 透明度
        app.set_bg("#2b2d31")
        root.update()
        check("深色底自动切浅色字", app.t.dark and app.t.fg == "#f2f3f6", app.t.fg)
        check("窗口底色已应用", app.header.cget("bg") == app.t.head, app.header.cget("bg"))
        app.set_alpha(0.85)
        check("透明度已应用", abs(float(app.root.attributes("-alpha")) - 0.85) < 0.02,
              app.root.attributes("-alpha"))
        # 截图用不透明，免得桌面文字透过来影响观感
        app.set_alpha(1.0)
        app.open_settings()
        root.update()
        shot(root, "settings.png")
        app.close_settings()

        app.set_bg("#fbf4e4")
        app.set_alpha(1.0)
        root.update()
        check("切回浅色底", (not app.t.dark) and app.t.bg == "#fbf4e4", app.t.bg)

    def step_collapse():
        # 需求 2：收起后变成贴边小条
        before_w = root.winfo_width()
        app.set_collapsed(True)
        root.update()
        check("收起后窗口更小", root.winfo_width() < before_w / 3,
              "%s -> %s" % (before_w, root.winfo_width()))
        check("收起后贴到屏幕边缘", app.store.ui["dock"] in ("left", "right"),
              app.store.ui["dock"])
        check("收起显示小长条", app.pill.winfo_ismapped())
        shot(root, "collapsed.png")

        app.set_collapsed(False)
        root.update()
        app.render()
        root.update()
        check("展开后输入框回来", app.footer.winfo_ismapped())
        check("展开后恢复原宽度", root.winfo_width() >= app.px(300) - 2, root.winfo_width())

    def step_shots():
        app.set_collapsed(False)
        app.root.geometry("%dx%d+%d+%d" % (app.px(320), app.px(470), app.px(180), app.px(140)))
        root.update()
        app.render()
        # 清掉鼠标悬停可能留下的高亮，截图更干净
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
    root.after(2100, step_theme)
    root.after(2600, step_collapse)
    root.after(3000, step_shots)
    root.after(3400, finish)
    root.mainloop()


if __name__ == "__main__":
    main()
