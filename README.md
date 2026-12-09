# 每日计划 · Windows 桌面小挂件

> 常驻桌面的每日计划卡片：随手记一条，做完勾掉一条。纯本地、不联网、不需要登录。

![界面预览](docs/preview.png)

一个用 Python + tkinter 写的 Windows 桌面小挂件（约 1000 行，运行时无第三方依赖）。
可以换底色、调透明度、贴边收起；计划按日期保存在本地，跨天自动切换。

| 设置面板 | 贴边收起 |
| --- | --- |
| ![设置](docs/settings.png) | ![收起](docs/collapsed.png) |

## 下载即用（不需要懂编程）

1. 打开本仓库右侧的 **[Releases](../../releases)** 页面，下载最新的 `DailyPlan-*-win64.zip`
2. **解压整个压缩包**到你想要的位置（例如 `D:\工具\`），会得到一个「每日计划」文件夹
3. 进入文件夹，双击 **`每日计划.exe`**

> 解压后请保留整个文件夹：里面的 `_internal` 是程序的一部分，只单独拷 exe 会启动失败。

> 首次运行 Windows 可能提示「Windows 已保护你的电脑」，因为 exe 没有购买代码签名证书。
> 点「更多信息」→「仍要运行」即可，之后不会再提示。

想开机自启：按 `Win + R`，输入 `shell:startup` 回车，把 `每日计划.exe` 的**快捷方式**拖进打开的文件夹。

## v1.1.0 更新了什么

- **设置面板**：背景颜色（7 个预设 + 自定义取色）、整窗透明度（40%–100%）、窗口置顶开关
- **收起更省地方**：收起后是一条贴着屏幕边缘的细长条，可以拖到屏幕左侧或右侧
- **输入框不再吃字**：底部灰色提示语改成浮层，输入框本身永远是空的，不会把提示词写进计划
- **计划可反复修改**：双击文字，或右键「编辑」，改多少次都行
- **计划可调顺序**：按住某一条上下拖动即可排序，右键菜单也有「上移 / 下移」
- **关闭不再误触**：右上角的 ✕ 去掉了，退出改为右键菜单或设置面板里的「退出每日计划」
- **输入框自适应**：窗口拉小时列表先收缩，输入框始终留在底部

## 用源码运行（需要 Python 3）

需要 Python 3.8+，且带 tkinter（python.org 的安装包默认包含，勾选 "Add python.exe to PATH"）。

| 方式 | 说明 |
| --- | --- |
| 双击 `launch.vbs` | 无窗口启动，最接近 exe 体验 |
| 双击 `run-console.cmd` | 出问题时用它启动，会保留报错信息 |
| `pythonw daily_plan.pyw` | 手动启动 |

重复启动不会开出第二个窗口，只会把已在运行的挂件叫到最前面。

## 怎么用

| 操作 | 效果 |
| --- | --- |
| 底部输入框写一条 + `回车` | 添加今天的计划（也可以点右侧 `＋`） |
| 单击圆圈或任务文字 | 打勾完成，文字变灰加删除线；再点一次取消 |
| **双击任务文字** | 就地修改，`回车` 保存、`Esc` 取消，可以反复改 |
| **按住某条上下拖动** | 调整顺序（出现一条紫色指示线表示插入位置） |
| 点右侧 `✕` | 删掉这一条 |
| 顶部进度条 | 显示今天完成了多少条 |
| 第二天打开 | 若昨天有没做完的，顶部提示「一键顺延」，把它们带到今天 |
| 右键任务 | 编辑 / 上移 / 下移 / 删除 |
| 右键空白处 | 清除已完成 / 清空今天 / 设置 / 收起 / 退出 |

窗口操作：拖动标题区移动、右下角小三角缩放，右上角有 `设置` / `置顶` / `收起`。
**退出**在右键菜单或设置面板里（避免误触）。

## 设置

点右上角 `设置`：

- **背景颜色**：白、米黄、浅灰、浅蓝、浅绿、深灰、墨黑，也可以「自定义…」用系统取色器挑任意颜色。
  选深色底时会自动把文字换成浅色。
- **透明度**：40%–100%，拖动滑杆实时生效，窗口会变成半透明的悬浮卡片。
- **窗口置顶**：开 / 关。

设置会记住，下次启动保持原样。

## 数据存在哪

```
%APPDATA%\DailyPlan\plan.json
```

- 按日期分组保存，跨天不丢；复制走整个 `DailyPlan` 文件夹就是完整备份。
- 文件损坏时会自动改名为 `plan.json.bak` 并重新开始，不会覆盖丢内容。
- 同目录的 `app.log` 是运行日志，出问题时把它发出来便于排查。
- 换电脑：把 `plan.json` 放到新电脑的同一位置即可。

## 项目结构

```
daily_plan.pyw        挂件主程序（全部界面和逻辑都在这一个文件里）
launch.vbs            无窗口启动器（源码方式）
run-console.cmd       带报错的启动器（源码方式，排错用）
每日计划.ico           应用图标
docs/*.png            README 里的界面截图
tools/_selftest.py    自检脚本：跑一遍全部交互并重新生成截图
tools/_build_icon.py  重新生成图标
tools/publish.py      发布到 GitHub 的脚本（走 API，不需要装 Git）
```

## 常见问题

**双击没有任何反应？**
用 `run-console.cmd` 启动，窗口里会显示具体原因（多数是没装 Python 或缺少 tkinter）。

**为什么提供的是文件夹而不是单个 exe？**
单文件 exe（PyInstaller `--onefile`）每次启动都要先把自己解压到系统的临时目录，
遇到临时目录权限异常、或被杀毒软件扫描时会启动失败。目录版不依赖临时目录，启动更快，
被误报的概率也更低。代价是要保留整个文件夹。

**挂件跑到屏幕外面了？**
删掉 `%APPDATA%\DailyPlan\plan.json` 里的 `"window"` 段，下次启动会回到默认位置。

**收起后找不到了？**
收起时是一条贴边的细长条，颜色跟随你的底色设置；如果底色和壁纸接近可能不明显，
把鼠标移到屏幕左右两侧靠上下三分之一处找一下，或直接双击桌面快捷方式把它叫出来。

**exe 被杀毒软件拦了？**
这是 PyInstaller 打包程序常见的误报。可以改用源码方式运行（`launch.vbs`），或把 exe 加入白名单。

## 开发

```bash
python tools/_selftest.py                     # 全部交互自检 + 重新生成 docs/*.png
python tools/_build_icon.py                   # 重新生成 每日计划.ico

python tools/publish.py --repo daily-plan-widget --dry-run          # 看会传哪些文件
python tools/publish.py --repo daily-plan-widget --release v1.1.0   # 上传并发布 Release
```

打包（需要 `pip install pyinstaller`）：

```bash
pyinstaller --noconfirm --clean --onedir --noconsole --name DailyPlan ^
    --icon 每日计划.ico daily_plan.pyw
```

然后把 `dist/DailyPlan/` 改名成 `dist/每日计划/`、把里面的 `DailyPlan.exe` 改名成 `每日计划.exe`，
再压成 zip 作为 Release 附件。

`tools/publish.py` 只需要一个 GitHub token（`repo` 权限），不需要本机安装 Git；
token 从环境变量 `GITHUB_TOKEN` 或仓库根目录的 `.gh-token.txt` 读取。

## License

[MIT](LICENSE)

---

**English** — A small always-on-top daily-plan widget for the Windows desktop, written in
Python + tkinter. Download `DailyPlan-*-win64.zip` from Releases, unzip the folder and run
`每日计划.exe` (no Python needed), or use `launch.vbs` if you already have Python 3.
Themes, opacity, edge-docking, inline editing and drag-to-reorder are built in.
Data lives in `%APPDATA%\DailyPlan\plan.json`. MIT licensed.
