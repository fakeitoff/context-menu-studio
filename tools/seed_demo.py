"""开发辅助：在指定目录生成演示用 settings.json / history.json（仅用于截图与界面自测，不接触注册表）。

用法：python tools/seed_demo.py .tmp_testdata_dark [dark|light]
"""
from __future__ import annotations

import json
import os
import sys

BLOCK = "Software" + "\\" + "Microsoft" + "\\" + "Windows" + "\\" + "CurrentVersion" + "\\" + "Shell Extensions" + "\\" + "Blocked"


def seed(base: str, theme: str = "dark") -> None:
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, "settings.json"), "w", encoding="utf-8") as fh:
        json.dump({"theme": theme, "scope": "user"}, fh, ensure_ascii=False)

    def change(hive, key, name, old_exists=False):
        return {
            "hive": hive,
            "key": key,
            "name": name,
            "old_exists": old_exists,
            "old_type": 1 if old_exists else None,
            "old_data": "" if old_exists else None,
            "new_exists": True,
            "new_type": 1,
            "new_data": "",
        }

    workbuddy = "\\".join(["Software", "Classes", "Directory", "shell", "WorkBuddy"])
    decrypt = "\\".join(
        ["Software", "Classes", "Directory", "shell", "UpdateEncryptionSettings", "shell", "Decrypt"]
    )
    ops = [
        {
            "id": "a1b2c3d4e5f6",
            "time": "2026-12-20 02:18:41",
            "title": "屏蔽新式上下文菜单：ChatGPT · OpenProjectInCodex",
            "detail": "CLSID {D28D30E7-17F3-41D9-93F0-9BAE6DC4884B} · 包 OpenAI.Codex_26.1215.5372.0_x64__2p2nqsd0c76g0 · "
            "作用域：当前用户。屏蔽以 CLSID 为单位，会同时隐藏该提供程序在所有位置的全部菜单项；重启资源管理器后生效。",
            "changes": [change("user", BLOCK, "{D28D30E7-17F3-41D9-93F0-9BAE6DC4884B}")],
            "undone": False,
        },
        {
            "id": "b2c3d4e5f6a1",
            "time": "2026-12-20 02:19:03",
            "title": "禁用经典上下文菜单：用 WorkBuddy 打开（文件夹）",
            "detail": "HKEY_LOCAL_MACHINE\\" + workbuddy + " · 作用域：所有用户。重启资源管理器后生效。",
            "changes": [change("machine", workbuddy, "LegacyDisable")],
            "undone": False,
        },
        {
            "id": "c3d4e5f6a1b2",
            "time": "2026-12-20 02:19:27",
            "title": "屏蔽 Shell 扩展：7-Zip（上下文菜单扩展）",
            "detail": "CLSID {23170F69-40C1-278A-1000-000100020000} · 位置 文件夹 · 作用域：当前用户。"
            "屏蔽以 CLSID 为单位，会同时影响该扩展的所有注册位置；重启资源管理器后生效。",
            "changes": [change("user", BLOCK, "{23170F69-40C1-278A-1000-000100020000}")],
            "undone": False,
        },
        {
            "id": "d4e5f6a1b2c3",
            "time": "2026-12-20 02:20:02",
            "title": "禁用经典上下文菜单：文件所有权 › 个人（文件夹）",
            "detail": "HKEY_LOCAL_MACHINE\\" + decrypt + " · 作用域：所有用户。重启资源管理器后生效。",
            "changes": [change("machine", decrypt, "LegacyDisable")],
            "undone": True,
        },
    ]
    with open(os.path.join(base, "history.json"), "w", encoding="utf-8") as fh:
        json.dump(ops, fh, ensure_ascii=False, indent=1)
    print("seeded", os.path.abspath(base))


if __name__ == "__main__":
    seed(sys.argv[1] if len(sys.argv) > 1 else ".tmp_testdata_dark", sys.argv[2] if len(sys.argv) > 2 else "dark")
