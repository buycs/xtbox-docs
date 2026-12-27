#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Android 交互式采图 + 抓控件坐标脚本

功能：
1. 读取 scripts/shots.json 中 platform == "android" 的 7 条任务
2. 默认按防错顺序提示采图：
   - 阶段 1（未建排课，保留首页 3 步引导条）：02-permissions-health、01-home-player
   - 阶段 2（建好演示排课后）：05-schedule-home、06-plan-editor、04-cloud-openlist、07-android-remote-qr、03-library-actions
3. 支持 --only <id> 单独重拍某一张
4. 每张截图保存为 scripts/raw/<id>.png，并用 uiautomator dump 拉取 scripts/raw/<id>.xml（失败自动重试 1 次）
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SHOTS_JSON = SCRIPT_DIR / "shots.json"
RAW_DIR = SCRIPT_DIR / "raw"

# 防错采图顺序：先在未排课状态拍 02、01（保留引导条），再建排课后拍其余 5 张
RECOMMENDED_ORDER = [
    "02-permissions-health",
    "01-home-player",
    "05-schedule-home",
    "06-plan-editor",
    "04-cloud-openlist",
    "07-android-remote-qr",
    "03-library-actions",
]
SCHEDULE_PROMPT_BEFORE = "05-schedule-home"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def find_adb(explicit: str | None = None) -> str:
    """定位可用的 adb 可执行文件。"""
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return str(p)
        sys.exit(f"[错误] 指定的 adb 不存在：{explicit}")

    found = shutil.which("adb")
    if found:
        return found

    candidates: list[Path] = []
    for env_key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = os.environ.get(env_key)
        if val:
            candidates.append(Path(val) / "platform-tools" / "adb.exe")

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(
            Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / "adb.exe"
        )

    candidates.extend(
        [
            Path(r"C:\Android\platform-tools\adb.exe"),
            Path(r"D:\Android\Sdk\platform-tools\adb.exe"),
            Path(r"E:\Android\Sdk\platform-tools\adb.exe"),
            Path(r"E:\Android SDK\platform-tools\adb.exe"),
            Path(r"E:\Android\platform-tools\adb.exe"),
        ]
    )

    for c in candidates:
        if c.is_file():
            return str(c)

    sys.exit(
        "[错误] 未找到 adb。请安装 Android Platform Tools 并加入 PATH，"
        "或使用 --adb <adb.exe路径> 指定。"
    )


def run_text(args: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        check=check,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def check_single_online_device(adb: str) -> str:
    res = run_text([adb, "devices"], check=True)
    online = [
        line.split()[0]
        for line in res.stdout.splitlines()[1:]
        if len(line.split()) >= 2 and line.split()[1] == "device"
    ]
    if len(online) != 1:
        sys.exit(f"[错误] 需要唯一在线设备，当前检测到：{online or '无'}。")
    return online[0]


def capture_png(adb: str, serial: str, out_png: Path) -> None:
    """使用二进制 stdout 直接保存截图，避免 Windows shell 重定向损坏 PNG。"""
    res = subprocess.run(
        [adb, "-s", serial, "exec-out", "screencap", "-p"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if res.returncode != 0 or not res.stdout.startswith(PNG_MAGIC):
        err = res.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"screencap 失败（返回码 {res.returncode}）：{err}")
    out_png.write_bytes(res.stdout)


def dump_ui_xml(adb: str, serial: str, out_xml: Path, retries: int = 1) -> None:
    """执行 uiautomator dump 并拉取 XML，失败自动重试。"""
    remote_xml = "/sdcard/ui.xml"
    last_err = ""

    for attempt in range(retries + 1):
        dump_res = run_text(
            [adb, "-s", serial, "shell", "uiautomator", "dump", remote_xml]
        )
        dump_out = (dump_res.stdout + "\n" + dump_res.stderr).strip()
        if dump_res.returncode == 0 and "ERROR" not in dump_out.upper():
            if out_xml.exists():
                out_xml.unlink()
            pull_res = run_text([adb, "-s", serial, "pull", remote_xml, str(out_xml)])
            if pull_res.returncode == 0 and out_xml.exists() and out_xml.stat().st_size > 0:
                return
            last_err = f"pull 失败：{pull_res.stdout} {pull_res.stderr}".strip()
        else:
            last_err = f"dump 失败：{dump_out}"

        if attempt < retries:
            print(f"  [重试] uiautomator 获取失败（{last_err}），0.8 秒后重试...")
            time.sleep(0.8)

    raise RuntimeError(f"未能获取 UI 层级 XML：{last_err}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Android 交互式采图与 UI 坐标抓取")
    parser.add_argument("--only", type=str, default=None, help="仅重拍指定 shot id")
    parser.add_argument("--adb", type=str, default=None, help="手动指定 adb.exe 路径")
    args = parser.parse_args()

    if not SHOTS_JSON.is_file():
        sys.exit(f"[错误] 未找到配置文件：{SHOTS_JSON}")

    config = json.loads(SHOTS_JSON.read_text(encoding="utf-8"))
    android_shots = {
        s["id"]: s for s in config.get("shots", []) if s.get("platform") == "android"
    }

    if args.only:
        if args.only not in android_shots:
            sys.exit(
                f"[错误] 未找到 Android 任务：{args.only}。可选：{', '.join(android_shots)}"
            )
        task_ids = [args.only]
    else:
        # 先按推荐顺序排列，若有新增未列入顺序表的 android shot 也自动追加在末尾
        task_ids = [sid for sid in RECOMMENDED_ORDER if sid in android_shots]
        for sid in android_shots:
            if sid not in task_ids:
                task_ids.append(sid)

    adb = find_adb(args.adb)
    serial = check_single_online_device(adb)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[设备] 已连接唯一在线设备：{serial}，共 {len(task_ids)} 张待采图。")

    for idx, sid in enumerate(task_ids, start=1):
        shot = android_shots[sid]

        if not args.only and sid == SCHEDULE_PROMPT_BEFORE:
            print("\n" + "#" * 60)
            print("【阶段切换提示】02 与 01 已完成！")
            print("请现在在 App 中建好 1～2 条演示排课（例如：早起磨耳朵 / 睡前故事），")
            print("绑上刚才推送的 01-牛津树1阶 或 02-英文儿歌精选 目录，然后继续后续采图。")
            print("#" * 60)

        print(f"\n[{idx}/{len(task_ids)}] {sid} — {shot.get('title', '')}")
        print(f"  文档：{shot.get('doc_file', '')}")
        print(f"  操作指引：{shot.get('capture_guide', '')}")

        user_in = input("  切好页面后按 [回车] 采图（输入 s 跳过，q 退出）：").strip().lower()
        if user_in == "q":
            print("已手动终止采图。")
            return
        if user_in == "s":
            print(f"  [跳过] {sid}")
            continue

        out_png = RAW_DIR / f"{sid}.png"
        out_xml = RAW_DIR / f"{sid}.xml"

        try:
            capture_png(adb, serial, out_png)
            print(f"  [OK] 截图已保存：{out_png.name}（{out_png.stat().st_size // 1024} KB）")
        except Exception as exc:
            print(f"  [失败] 截屏异常：{exc}")
            continue

        try:
            dump_ui_xml(adb, serial, out_xml, retries=1)
            print(f"  [OK] 控件树已保存：{out_xml.name}（{out_xml.stat().st_size // 1024} KB）")
        except Exception as exc:
            print(f"  [警告] {exc}")

    print("\n采图流程结束！下一步可运行：python scripts/annotate_and_preview.py")


if __name__ == "__main__":
    main()
