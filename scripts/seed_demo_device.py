#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空测试机灌入纯净演示数据脚本

功能：
1. 检查 adb devices，确保只有唯一在线设备
2. 可选参数 --install-apk：自动安装指定目录下的最新 debug APK（默认包名 com.xunting）
3. 使用 Python 标准库 wave 生成 3 组 15 秒静音演示音频，推送至 /sdcard/Xunting/
4. 触发 Android 系统媒体扫描，并打印后续手动授权与刷新指引
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

DEFAULT_APK_DIR = Path(
    r"E:\business\listen\xunting\android-app\app\build\outputs\apk\debug"
)
DEFAULT_PACKAGE = "com.xunting"
DEVICE_ROOT = "/sdcard/Xunting"

# 3 组演示目录及音频文件清单（均为 15 秒静音 WAV，标准库生成，无需 ffmpeg）
DEMO_GROUPS: list[tuple[str, list[str]]] = [
    (
        "01-牛津树1阶",
        [
            "01_At_School.wav",
            "02_The_Lost_Teddy.wav",
            "03_The_Little_Red_Hen.wav",
            "04_The_Toys_Party.wav",
        ],
    ),
    (
        "02-英文儿歌精选",
        [
            "01_Twinkle_Star.wav",
            "02_Wheels_on_the_Bus.wav",
        ],
    ),
    (
        "03-睡前故事集",
        [
            "01_小红帽.wav",
            "02_三只小猪.wav",
        ],
    ),
]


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
        "[错误] 未找到 adb。请安装 Android Platform Tools 并将其加入 PATH，"
        "或使用 --adb <adb.exe路径> 指定。"
    )


def run_cmd(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    """统一执行外部命令，强制 UTF-8 解码避免 Windows GBK 报错。"""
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
    """确认 adb devices 中仅有一台在线设备（状态为 device）。"""
    res = run_cmd([adb, "devices"], check=True)
    online: list[str] = []
    others: list[str] = []

    for line in res.stdout.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            serial, state = parts[0], parts[1]
            if state == "device":
                online.append(serial)
            else:
                others.append(f"{serial} ({state})")

    if len(online) == 0:
        detail = f"（检测到异常状态：{', '.join(others)}）" if others else ""
        sys.exit(
            f"[错误] 未检测到在线 Android 设备{detail}。"
            "请确认 USB 调试已开启并在手机上允许授权。"
        )
    if len(online) > 1:
        sys.exit(
            f"[错误] 检测到多台在线设备：{', '.join(online)}。"
            "请只保留 1 台空测试机连接后再运行。"
        )
    return online[0]


def find_latest_apk(apk_dir: Path, preferred_abi: str | None = None) -> Path:
    """查找目录下修改时间最新的 .apk 文件，优先匹配设备 ABI。"""
    if not apk_dir.is_dir():
        sys.exit(f"[错误] APK 目录不存在：{apk_dir}")
    apks = sorted(
        apk_dir.glob("*.apk"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not apks:
        sys.exit(f"[错误] 在 {apk_dir} 下未找到任何 .apk 文件。")
    if preferred_abi:
        matched = [p for p in apks if preferred_abi in p.name]
        if matched:
            return matched[0]
    return apks[0]


def create_silent_wav(
    path: Path, duration_sec: int = 15, sample_rate: int = 8000
) -> None:
    """使用标准库 wave 生成指定时长的 16-bit 单声道静音 WAV 文件。"""
    num_frames = duration_sec * sample_rate
    silence_frame = b"\x00\x00"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        # 分块写入，避免单次大对象占用
        chunk_frames = sample_rate
        remaining = num_frames
        while remaining > 0:
            n = min(chunk_frames, remaining)
            wf.writeframes(silence_frame * n)
            remaining -= n


def install_apk(adb: str, serial: str, apk_path: Path, package: str) -> None:
    """安装最新 debug APK 并验证包名已安装。"""
    print(f"[APK] 正在安装：{apk_path}")
    res = run_cmd([adb, "-s", serial, "install", "-r", "-t", str(apk_path)], check=False)
    output = (res.stdout + "\n" + res.stderr).strip()
    if res.returncode != 0 or "Success" not in output:
        sys.exit(f"[错误] APK 安装失败：\n{output}")
    print(f"[APK] 安装成功（包名：{package}）。")


def push_demo_audios(adb: str, serial: str, duration_sec: int = 15) -> list[str]:
    """生成 3 组静音演示音频并推送到测试机 /sdcard/Xunting/。"""
    pushed_paths: list[str] = []

    with tempfile.TemporaryDirectory(prefix="xunting_demo_") as tmp:
        tmp_root = Path(tmp)
        for group_name, files in DEMO_GROUPS:
            remote_dir = f"{DEVICE_ROOT}/{group_name}"
            mkdir_res = run_cmd(
                [adb, "-s", serial, "shell", "mkdir", "-p", f"'{remote_dir}'"],
                check=False,
            )
            if mkdir_res.returncode != 0:
                sys.exit(f"[错误] 创建设备目录失败：{remote_dir}\n{mkdir_res.stderr}")

            local_dir = tmp_root / group_name
            local_dir.mkdir(parents=True, exist_ok=True)
            print(f"[音频] 正在生成并推送：{remote_dir}/ （{len(files)} 个文件）")

            for fname in files:
                local_file = local_dir / fname
                remote_file = f"{remote_dir}/{fname}"
                create_silent_wav(local_file, duration_sec=duration_sec)
                push_res = run_cmd(
                    [adb, "-s", serial, "push", str(local_file), remote_file],
                    check=False,
                )
                if push_res.returncode != 0:
                    sys.exit(
                        f"[错误] 推送失败：{fname}\n"
                        f"{push_res.stdout}\n{push_res.stderr}"
                    )
                pushed_paths.append(remote_file)

    return pushed_paths


def trigger_media_scan(adb: str, serial: str, remote_files: list[str]) -> None:
    """触发 Android 媒体库扫描（兼容新旧系统版本）。"""
    print("[扫描] 正在触发系统媒体扫描...")
    for path in remote_files:
        run_cmd(
            [
                adb,
                "-s",
                serial,
                "shell",
                "am",
                "broadcast",
                "-a",
                "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                "-d",
                f"'file://{path}'",
            ],
            check=False,
        )

    # Android 10+ 附加触发 external_primary 扫描（旧机型不支持时静默忽略）
    run_cmd(
        [
            adb,
            "-s",
            serial,
            "shell",
            "content",
            "call",
            "--uri",
            "content://media",
            "--method",
            "scan_volume",
            "--arg",
            "external_primary",
        ],
        check=False,
    )
    print("[扫描] 媒体扫描指令已发送。")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="向空测试机灌入纯净演示音频数据（可选安装最新 debug APK）"
    )
    parser.add_argument(
        "--install-apk",
        action="store_true",
        help="自动安装默认目录下的最新 debug APK（包名 com.xunting）",
    )
    parser.add_argument(
        "--apk-dir",
        type=Path,
        default=DEFAULT_APK_DIR,
        help="自定义 debug APK 所在目录",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=15,
        help="每条演示静音音频时长（秒），默认 15",
    )
    parser.add_argument("--adb", type=str, default=None, help="手动指定 adb.exe 路径")
    args = parser.parse_args()

    adb = find_adb(args.adb)
    serial = check_single_online_device(adb)
    print(f"[设备] 已连接唯一在线设备：{serial}（adb: {adb}）")

    if args.install_apk:
        abi_res = run_cmd(
            [adb, "-s", serial, "shell", "getprop", "ro.product.cpu.abi"],
            check=False,
        )
        device_abi = abi_res.stdout.strip() or None
        apk = find_latest_apk(args.apk_dir, preferred_abi=device_abi)
        install_apk(adb, serial, apk, DEFAULT_PACKAGE)

    pushed = push_demo_audios(adb, serial, duration_sec=args.duration)
    trigger_media_scan(adb, serial, pushed)

    print("\n" + "=" * 60)
    print(f"演示数据灌入完成！共推送 {len(pushed)} 条 {args.duration}s 静音 WAV 到 {DEVICE_ROOT}/")
    print("请接下来在测试机上完成：")
    print(f"  1. 打开「拾级伴听」（{DEFAULT_PACKAGE}）。")
    print("  2. 在「权限与保活体检」中完成 4 项必查权限授权：")
    print("     - 本地音频存储权限（Android 11+ 开启「所有文件访问权限」）")
    print("     - 通知权限")
    print("     - 电池优化白名单")
    print("     - 精确闹钟权限")
    print("  3. 进入底部「资源 → 本地资源」，点击右上角刷新按钮加载 3 组演示音频。")
    print("  4. 暂不要新建排课！接下来请先运行 scripts/capture_android.py 采图 02 和 01。")
    print("=" * 60)


if __name__ == "__main__":
    main()
