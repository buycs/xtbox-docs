#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
成品图质检 + 批量解除 [待补截图] 注释 + 构建验证脚本

功能：
1. 校验 docs/public/images/listen/ 下 shots.json 定义的全部 9 张 .webp 存在且 <= max_file_size_kb (150KB)
2. 批量将 docs/listen/*.md 中的 `<!-- [待补截图] ![...](...) -->` 还原为正常 Markdown 图片行
3. 执行 `npm.cmd run docs:build` 验证零报错（绝不自动 git commit / git push）
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
SHOTS_JSON = SCRIPT_DIR / "shots.json"
LISTEN_DOCS_DIR = REPO_ROOT / "docs" / "listen"

# 兼容两种形式：
#   <!-- [待补截图] ![alt](/images/listen/xx.webp) -->
#   <!-- [待补截图] (![alt](/images/listen/xx.webp)) -->
PLACEHOLDER_RE = re.compile(
    r"<!--\s*\[待补截图\]\s*\(?(\!\[[^\]]*\]\([^)]+\))\)?\s*-->"
)


def check_images(config: dict) -> list[str]:
    """校验所有成品 .webp 是否存在且未超出体积上限。"""
    output_dir = REPO_ROOT / config.get("output_dir", "docs/public/images/listen")
    max_kb = float(config.get("style", {}).get("max_file_size_kb", 150))
    errors: list[str] = []

    print(f"[1/3] 校验成品图片（目录：{output_dir}，上限 <= {max_kb:.0f} KB）")
    for shot in config.get("shots", []):
        sid = shot["id"]
        path = output_dir / f"{sid}.webp"
        if not path.is_file():
            errors.append(f"缺失图片：{path.name}")
            print(f"  [MISSING] {path.name}")
            continue
        size_kb = path.stat().st_size / 1024
        if size_kb > max_kb:
            errors.append(f"体积超限：{path.name} ({size_kb:.1f} KB > {max_kb:.0f} KB)")
            print(f"  [TOO BIG] {path.name}  ({size_kb:.1f} KB)")
        else:
            print(f"  [OK]      {path.name}  ({size_kb:.1f} KB)")
    return errors


def restore_markdown_images() -> int:
    """将 docs/listen/*.md 中的 [待补截图] 注释批量还原为正常图片引用。"""
    print("\n[2/3] 解除 docs/listen/*.md 中的 [待补截图] 注释")
    total_restored = 0
    for md_path in sorted(LISTEN_DOCS_DIR.glob("*.md")):
        content = md_path.read_text(encoding="utf-8")
        new_content, count = PLACEHOLDER_RE.subn(r"\1", content)
        if count > 0:
            md_path.write_text(new_content, encoding="utf-8")
            total_restored += count
            print(f"  [还原] {md_path.name}：{count} 处")
    if total_restored == 0:
        print("  [提示] 未发现待还原的 [待补截图] 注释（可能此前已还原）。")
    else:
        print(f"  [OK] 共还原 {total_restored} 处图片引用。")
    return total_restored


def run_build() -> None:
    """运行 VitePress 构建验证零报错。"""
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    print(f"\n[3/3] 执行构建验证：{npm_cmd} run docs:build")
    res = subprocess.run(
        [npm_cmd, "run", "docs:build"],
        cwd=str(REPO_ROOT),
        check=False,
    )
    if res.returncode != 0:
        sys.exit(f"[错误] docs:build 失败（退出码 {res.returncode}）。")


def main() -> None:
    if not SHOTS_JSON.is_file():
        sys.exit(f"[错误] 未找到配置文件：{SHOTS_JSON}")

    config = json.loads(SHOTS_JSON.read_text(encoding="utf-8"))
    errors = check_images(config)
    if errors:
        print("\n[阻断] 图片质检未通过，未修改任何 Markdown 文档：")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)

    restore_markdown_images()
    run_build()

    print("\n" + "=" * 60)
    print("质检、注释还原与 docs:build 构建验证全部通过！")
    print("注意：本脚本不会自动执行 git commit 或 git push，请确认效果后再手动提交。")
    print("=" * 60)


if __name__ == "__main__":
    main()
