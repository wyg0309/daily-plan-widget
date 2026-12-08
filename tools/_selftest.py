# -*- coding: utf-8 -*-
"""挂件自测：在临时数据目录里跑一遍添加/勾选/改名/删除/顺延，并截图"""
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

results = []


def check(name, ok, extra=""):
    results.append((name, ok, extra))
    print(("PASS " if ok else "FAIL ") + name + ((" :: " + extra) if extra else ""))


def load_module():
    spec = importlib.util.spec_from_file_location("dpw", APP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    tmp = tempfile.mkdtemp(prefix="dptest-")
    os.environ["APPDATA"] = tmp
    folder = os.path.join(tmp, "DailyPlan")
    os.makedirs(folder, exist_ok=True)

    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    with open(os.path.join(folder, "plan.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1,
                   "days": {yesterday: [
                       {"id": "y1", "text": "昨天没做完的事", "done": False},
                       {"id": "y2", "text": "昨天已经做完的事", "done": True}]},
                   "window": {}}, f, ensure_ascii=False)

    mod = load_module()
    messagebox.askyesno = lambda *a, **k: True
    mod.enable_dpi_awareness()
    root = tk.Tk()
    root.title(mod.APP_NAME)
    app = mod.DailyPlanApp(root)

    def add(text):
        app._placeholder_on = False
        app.entry.delete(0, "end")
        app.entry.insert(0, text)
        app.add_from_entry()

    def step0():
        check("顺延提示出现", app.carry_bar.winfo_ismapped(), "")
        app.carry_over()
        check("顺延后纳入昨天未完成项", len(app.store.tasks(app.day)) == 1,
              str([t["text"] for t in app.store.tasks(app.day)]))

    def step1():
        for text in ["写完本周周报", "读 30 分钟书", "下午三点产品评审"]:
            add(text)
        check("添加三条计划", len(app.store.tasks(app.day)) == 4,
              str(len(app.store.tasks(app.day))))

    def step2():
        tasks = app.store.tasks(app.day)
        app._do_toggle(tasks[1])
        app.store.rename(app.day, tasks[0]["id"], "写完本周周报（含数据）")
        app.delete_task(tasks[3])
        tasks = app.store.tasks(app.day)
        check("勾选生效", tasks[1].get("done") is True, tasks[1]["text"])
        check("改名生效", tasks[0]["text"] == "写完本周周报（含数据）", tasks[0]["text"])
        check("删除生效", len(tasks) == 3, str(len(tasks)))

    def step3():
        root.update_idletasks()
        x, y = root.winfo_rootx(), root.winfo_rooty()
        w, h = root.winfo_width(), root.winfo_height()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
        img.save(os.path.join(ROOT, "docs", "preview.png"))
        print("window bbox", (x, y, w, h), "dpi scale", app.scale)
        app.set_collapsed(True)
        root.update()
        app.set_collapsed(False)
        root.update()
        check("收起/展开不崩溃", True)
        with open(app.store.path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        check("已写入磁盘", len(saved["days"]) == 2, str(list(saved["days"])))

    def finish():
        root.destroy()
        bad = [r for r in results if not r[1]]
        print("SELFTEST " + ("OK" if not bad else "FAILED %d" % len(bad)))
        print("temp:", tmp)

    root.after(300, step0)
    root.after(600, step1)
    root.after(1000, step2)
    root.after(1500, step3)
    root.after(2300, finish)
    root.mainloop()


if __name__ == "__main__":
    main()
