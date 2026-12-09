#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把本仓库发布到 GitHub —— 走 REST API，**不需要安装 Git**。

用法：
    python tools/publish.py --repo daily-plan-widget
    python tools/publish.py --repo daily-plan-widget --release v1.0.0   # 顺便发一个 Release
    python tools/publish.py --repo daily-plan-widget --private          # 私有仓库
    python tools/publish.py --repo daily-plan-widget --dry-run          # 只看会传哪些文件

Token 读取顺序：
    1. 环境变量 GITHUB_TOKEN / GH_TOKEN
    2. 仓库根目录 .gh-token.txt
    3. 仓库上一级目录 .gh-token.txt
    4. 用户主目录 .gh-token.txt

Token 需要 repo 权限（classic token 勾选 repo 即可）。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
UA = "daily-plan-publisher"

SKIP_DIRS = {".git", "build", "build2", "dist", "__pycache__", ".idea", ".vscode", "node_modules"}
SKIP_FILES = {".gh-token.txt", ".DS_Store", "Thumbs.db", "icon-128.png"}
SKIP_SUFFIX = (".pyc", ".pyo", ".log", ".tmp", ".bak")


# --------------------------------------------------------------------------
def find_token() -> str:
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    for path in (os.path.join(ROOT, ".gh-token.txt"),
                 os.path.join(os.path.dirname(ROOT), ".gh-token.txt"),
                 os.path.join(os.path.expanduser("~"), ".gh-token.txt")):
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8-sig") as f:
                value = f.read().strip()
            if value:
                return value
    return ""


def call(method: str, url: str, token: str, payload=None, raw: bytes | None = None,
         content_type: str | None = None):
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": UA,
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif raw is not None:
        data = raw
        headers["Content-Type"] = content_type or "application/octet-stream"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            body = response.read()
            return response.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as error:
        body = error.read()
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"message": body.decode("utf-8", "replace")}
        return error.code, parsed
    except urllib.error.URLError as error:
        return 0, {"message": "网络错误：%s" % error.reason}


def die(message: str) -> None:
    print("\n[×] " + message)
    sys.exit(1)


# --------------------------------------------------------------------------
def collect_files() -> list[str]:
    found = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            if name in SKIP_FILES or name.lower().endswith(SKIP_SUFFIX):
                continue
            full = os.path.join(base, name)
            rel = os.path.relpath(full, ROOT).replace("\\", "/")
            if rel.startswith("_"):
                continue            # 本地临时文件（_shot.py、_exe_test.png 之类）
            found.append(rel)
    return found


def ensure_repo(login: str, repo: str, private: bool, description: str, token: str) -> bool:
    status, body = call("GET", "%s/repos/%s/%s" % (API, login, repo), token)
    if status == 200:
        print("仓库已存在：%s" % body["html_url"])
        return True
    if status != 404:
        die("检查仓库失败（HTTP %s）：%s" % (status, body.get("message")))

    print("创建仓库 %s/%s（%s）…" % (login, repo, "私有" if private else "公开"))
    status, body = call("POST", "%s/user/repos" % API, token, {
        "name": repo,
        "description": description,
        "private": private,
        "has_issues": True,
        "has_wiki": False,
        "auto_init": False,
    })
    if status == 201:
        print("创建成功：%s" % body["html_url"])
        return True
    if status == 422:
        print("同名仓库已存在，继续使用它。")
        return True
    die("创建仓库失败（HTTP %s）：%s" % (status, body.get("message")))


def upload_file(login: str, repo: str, rel: str, token: str, branch: str) -> str:
    full = os.path.join(ROOT, rel)
    with open(full, "rb") as f:
        content = base64.b64encode(f.read()).decode("ascii")

    url = "%s/repos/%s/%s/contents/%s" % (API, login, repo, urllib.parse.quote(rel))
    status, body = call("GET", url + "?ref=" + branch, token)
    payload = {"message": "sync: " + rel, "content": content, "branch": branch}
    action = "新增"
    if status == 200 and isinstance(body, dict) and body.get("sha"):
        payload["sha"] = body["sha"]
        action = "更新"
    elif status not in (404,):
        if status == 0:
            die("无法连接 GitHub：%s" % body.get("message"))

    status, body = call("PUT", url, token, payload)
    if status not in (200, 201):
        die("上传 %s 失败（HTTP %s）：%s" % (rel, status, body.get("message")))
    return action


def upload_asset(login: str, repo: str, release: dict, path: str, name: str, token: str) -> None:
    if not os.path.isfile(path):
        print("跳过不存在的附件：%s" % path)
        return
    size_mb = os.path.getsize(path) / 1024.0 / 1024.0

    for item in release.get("assets", []):
        if item.get("name") == name:
            call("DELETE", "%s/repos/%s/%s/releases/assets/%d" % (API, login, repo, item["id"]), token)
            print("删除同名旧附件 %s" % name)

    with open(path, "rb") as f:
        raw = f.read()
    url = "%s/repos/%s/%s/releases/%d/assets?name=%s" % (
        UPLOADS, login, repo, release["id"], urllib.parse.quote(name))
    print("上传附件 %s（%.1f MB）…" % (name, size_mb))
    status, body = call("POST", url, token, raw=raw, content_type="application/octet-stream")
    if status not in (200, 201):
        die("上传附件失败（HTTP %s）：%s" % (status, body.get("message")))
    print("  -> %s" % body.get("browser_download_url"))


def make_release(login: str, repo: str, tag: str, zip_path: str | None,
                 exe_path: str | None, token: str) -> None:
    print("\n创建 Release %s …" % tag)
    notes = (
        "每日计划桌面小挂件。\n\n"
        "- **第一次用**：下载 `DailyPlan-%s-win64.zip`，解压整个文件夹，双击 `每日计划.exe`。\n"
        "- **已经有旧版本**：挂件里「设置 → 检查更新」可以只下载程序本体（约 2MB），"
        "或者下载 `DailyPlan-%s.exe` 直接替换旧的 exe 文件即可，计划数据不受影响。\n"
    ) % (tag, tag)
    status, body = call("POST", "%s/repos/%s/%s/releases" % (API, login, repo), token, {
        "tag_name": tag,
        "name": "每日计划 " + tag,
        "body": notes,
        "draft": False,
        "prerelease": False,
    })
    if status == 422:
        status, body = call("GET", "%s/repos/%s/%s/releases/tags/%s" % (API, login, repo, tag), token)
        if status != 200:
            die("Release 已存在但读取失败：%s" % body.get("message"))
    elif status != 201:
        die("创建 Release 失败（HTTP %s）：%s" % (status, body.get("message")))

    release = body
    print("Release 页面：%s" % release["html_url"])

    if zip_path:
        upload_asset(login, repo, release, zip_path, os.path.basename(zip_path), token)
    if exe_path:
        upload_asset(login, repo, release, exe_path, "DailyPlan-%s.exe" % tag, token)


# --------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="把本目录发布到 GitHub（无需 Git）")
    parser.add_argument("--repo", default="daily-plan-widget", help="仓库名")
    parser.add_argument("--private", action="store_true", help="创建为私有仓库")
    parser.add_argument("--description", default="Windows 桌面每日计划小挂件（Python + tkinter）")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--release", metavar="TAG", help="同时创建 Release，例如 v1.0.0")
    parser.add_argument("--asset", help="Release 附件；默认自动找 dist/*.zip")
    parser.add_argument("--exe", help="Release 里的独立 exe（更新用）；默认 dist/每日计划/每日计划.exe")
    parser.add_argument("--dry-run", action="store_true", help="只列出将上传的文件")
    args = parser.parse_args()

    files = collect_files()
    print("待上传文件 %d 个：" % len(files))
    for rel in files:
        print("  · " + rel)

    if args.dry_run:
        return

    token = find_token()
    if not token:
        die("没有找到 GitHub token。\n"
            "    1) 打开 https://github.com/settings/tokens/new 生成一个勾选 repo 的 token\n"
            "    2) 保存到 %s 里（只有一行）\n"
            "    或者设置环境变量 GITHUB_TOKEN" % os.path.join(ROOT, ".gh-token.txt"))

    status, me = call("GET", "%s/user" % API, token)
    if status != 200:
        die("token 无效或没有权限（HTTP %s）：%s" % (status, me.get("message")))
    login = me["login"]
    print("\n已登录：%s" % login)

    ensure_repo(login, args.repo, args.private, args.description, token)

    print("\n开始同步文件…")
    for rel in files:
        action = upload_file(login, args.repo, rel, token, args.branch)
        print("  %s %s" % (action, rel))

    if args.release:
        dist = os.path.join(ROOT, "dist")
        zip_path = args.asset
        if not zip_path and os.path.isdir(dist):
            zips = sorted(
                (os.path.join(dist, n) for n in os.listdir(dist) if n.lower().endswith(".zip")),
                key=os.path.getmtime, reverse=True)
            zip_path = zips[0] if zips else None

        exe_path = args.exe
        if not exe_path and os.path.isdir(dist):
            for candidate in (os.path.join(dist, "每日计划", "每日计划.exe"),
                              os.path.join(dist, "DailyPlan", "DailyPlan.exe")):
                if os.path.isfile(candidate):
                    exe_path = candidate
                    break

        make_release(login, args.repo, args.release, zip_path, exe_path, token)

    print("\n完成：https://github.com/%s/%s" % (login, args.repo))


if __name__ == "__main__":
    main()
