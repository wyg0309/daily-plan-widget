# 每日计划 · Windows 桌面小挂件

> 常驻桌面的每日计划卡片：随手记一条，做完勾掉一条。纯本地、不联网、不需要登录。
> 只有你自己点「检查更新」时才会联网。

![界面预览](docs/preview.png)

一个用 Python + tkinter 写的 Windows 桌面小挂件（约 2200 行，运行时无第三方依赖）。
圆角卡片、可换底色、背景可半透明（文字始终清晰）；计划按日期保存在本地，跨天自动切换。

## v1.4.0 更新了什么

- 右上角三个文字按钮换成**同系列线条图标**（设置 / 置顶 / 收起），鼠标悬停显示名称
- 标题和图标按钮**对齐到同一行**
- 右下角缩放手柄挪到留白处，**不再压住输入框**
- 收起样式简化为**方卡**（去掉竖条和横条）

## 下载即用（不需要懂编程）

1. 打开本仓库右侧的 **[Releases](../../releases)** 页面，下载最新的 `DailyPlan-*-win64.zip`
2. **解压整个压缩包**到你想要的位置（例如 `D:\工具\`），会得到一个「每日计划」文件夹
3. 进入文件夹，双击 **`每日计划.exe`**

> 解压后请保留整个文件夹：里面的 `_internal` 是程序的一部分，只单独拷 exe 会启动失败。

想开机自启：按 `Win + R`，输入 `shell:startup` 回车，把 `每日计划.exe` 的**快捷方式**拖进打开的文件夹。

## 更新

**已经有旧版本的人不用重新下载整个压缩包。**

- 打开挂件 → `设置` → **检查更新**
- 发现新版本后，顶部会出现一条提示，点「立即更新」
- 它只下载程序本体（约 2 MB，压缩包是 10 MB，因为大部分是 Python 运行时）
- 下载完自动替换并重启，**计划数据不受影响**（数据一直在 `%APPDATA%\DailyPlan`）

两个例外：

- **源码方式运行**（`launch.vbs`）时不会自动替换你的 `.py` 文件，只打开下载页；
- 如果某次更新**新增了依赖**（比如引入了新库），只换 exe 会缺文件，需要在 Release 说明里写明让人重下整包。

设置里还可以勾选「启动时检查更新」，默认关闭——不勾的话程序启动时不会联网。

## 收起样式

收起后是一枚 70×70 的小方卡，贴到最近的屏幕边缘，显示今日进度：

![收起](docs/pill.png)

可以上下拖动、拖到屏幕左边或右边，点一下展开。

![设置面板](docs/settings.png)

## 用源码运行（需要 Python 3）

需要 Python 3.8+，且带 tkinter（python.org 的安装包默认包含）。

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
| **按住某条上下拖动** | 调整顺序（出现紫色指示线表示插入位置） |
| 点右侧 `✕` | 删掉这一条 |
| 顶部进度条 | 显示今天完成了多少条 |
| 第二天打开 | 若昨天有没做完的，顶部提示「一键顺延」 |
| 右键任务 | 编辑 / 上移 / 下移 / 删除 |
| 右键空白处 | 清除已完成 / 清空今天 / 设置 / 收起 / 退出 |

窗口操作：拖动标题区移动、右下角小三角缩放，右上角是三个图标按钮（设置 / 置顶 / 收起），
鼠标悬停有文字提示。**退出**在右键菜单或设置面板里（右上角没有 ✕，避免误触）。

## 设置

- **背景颜色**：7 个预设 + 自定义取色，选深色底会自动换浅色文字
- **背景透明度**：30%–100%，只调卡片底色，文字不会跟着变淡
- **版本与更新**：当前版本、检查更新、启动时检查更新
- **窗口置顶**：开 / 关

## 数据存在哪

```
%APPDATA%\DailyPlan\plan.json
```

- 按日期分组保存，跨天不丢；复制走整个 `DailyPlan` 文件夹就是完整备份。
- 文件损坏时会自动改名为 `plan.json.bak` 并重新开始。
- 同目录的 `app.log` 是运行日志，出问题时把它发出来便于排查。
- 如果 `%APPDATA%` 不可写，程序会自动换到 `%LOCALAPPDATA%` 或程序目录（设置面板里能看到实际位置）。

## 项目结构

```
daily_plan.pyw        挂件主程序（全部界面和逻辑都在这一个文件里）
launch.vbs            无窗口启动器（源码方式）
run-console.cmd       带报错的启动器（源码方式，排错用）
每日计划.ico           应用图标
docs/*.png            README 里的界面截图
packaging/使用说明.txt  随压缩包一起发给使用者的简短说明
tools/_selftest.py    自检脚本：跑一遍全部交互并重新生成截图
tools/_build_icon.py  重新生成图标
tools/publish.py      发布到 GitHub 的脚本（走 API，不需要装 Git）
```

## 常见问题

**更新后我的计划还在吗？**
在。计划一直存在 `%APPDATA%\DailyPlan\plan.json`，更新只替换程序文件，不碰数据。

**更新失败怎么办？**
去 Releases 手动下载 `DailyPlan-版本.exe`，直接覆盖文件夹里的 `每日计划.exe` 就行（`_internal` 不用动）。

**透明度和想象的不一样？**
Windows 的窗口透明是「整窗一起变淡」，字也会跟着灰。所以这里没用系统透明，而是把卡片底色和窗口周围的
桌面颜色混合——看起来像半透明，但文字保持清晰。纯色或渐变桌面效果最好。

**为什么提供的是文件夹而不是单个 exe？**
单文件 exe（PyInstaller `--onefile`）每次启动都要先解压到系统临时目录，遇到临时目录权限异常或被杀毒软件
扫描时会启动失败。目录版不依赖临时目录，启动更快，被误报的概率也更低。

**双击没有任何反应？**
用 `run-console.cmd` 启动，窗口里会显示具体原因（多数是没装 Python 或缺少 tkinter）。

**挂件跑到屏幕外面 / 收起后找不到了？**
收起时是贴边的细长卡片，颜色跟随底色设置。把鼠标移到屏幕左右两侧靠上下三分之一处找一下，
或双击桌面快捷方式把它叫出来。位置记录在 `plan.json` 的 `"window"` 段，删掉即可回到默认位置。

## 开发

```bash
python tools/_selftest.py                     # 全部交互自检 + 重新生成 docs/*.png
python tools/_build_icon.py                   # 重新生成 每日计划.ico

python tools/publish.py --repo daily-plan-widget --dry-run
python tools/publish.py --repo daily-plan-widget --release v1.3.0
```

发布时会上传两个附件：`DailyPlan-<tag>-win64.zip`（整包，给新用户）和
`DailyPlan-<tag>.exe`（程序本体，给「检查更新」用）。挂件会找 Release 里第一个 `.exe` 附件。

打包（需要 `pip install pyinstaller`）：

```bash
pyinstaller --noconfirm --clean --onedir --noconsole --name DailyPlan ^
    --icon 每日计划.ico daily_plan.pyw
```

然后把 `dist/DailyPlan/` 改名成 `dist/每日计划/`、把里面的 `DailyPlan.exe` 改名成 `每日计划.exe`，
再压成 zip。

## License

[MIT](LICENSE)

---

**English** — A small always-on-desktop daily-plan widget for Windows, written in Python + tkinter
(no runtime dependencies). Rounded card, themes, background-only translucency, three collapsed
shapes, inline editing, drag-to-reorder, and a 2 MB self-updater. Data lives in
`%APPDATA%\DailyPlan\plan.json`. MIT licensed.
