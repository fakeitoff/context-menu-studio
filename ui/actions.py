"""行级“更多”操作的共享实现：复制、打开注册表位置、导出 .reg。"""
from __future__ import annotations

import os
import re
import subprocess

from PySide6.QtWidgets import QApplication, QFileDialog

from cms import paths, shellutil

HIVE_ROOTS = {"user": "HKEY_CURRENT_USER", "machine": "HKEY_LOCAL_MACHINE"}


def full_key(hive: str, key_path: str) -> str:
    return f"{HIVE_ROOTS.get(hive, hive)}\\{key_path}"


def copy_text(page, text: str, what: str) -> None:
    if not text:
        page.notify_info("没有可复制的内容", what + "为空。")
        return
    QApplication.clipboard().setText(text)
    page.notify_success("已复制", f"已复制{what}：{text[:120]}{'…' if len(text) > 120 else ''}")


def open_reg_key(page, hive: str, key_path: str) -> None:
    if not hive or not key_path:
        page.notify_info("没有注册表位置", "该项没有可直接打开的注册表位置（新式菜单项以 Blocked 值记录）。")
        return
    if shellutil.open_regedit_at(hive, key_path):
        page.notify_info("已打开注册表编辑器", f"已定位到 {full_key(hive, key_path)}（若未定位可手动粘贴复制的路径）。")
    else:
        detail = shellutil.get_last_regedit_error() or "启动 regedit.exe 失败。"
        page.notify_error(
            "无法打开注册表",
            f"{detail}\n提示：打开注册表编辑器需要管理员权限（UAC 确认）；如已取消 UAC，可重试并选择「是」。",
        )


def _safe_filename(name: str) -> str:
    text = re.sub(r'[\\/:*?"<>|\s]+', "_", (name or "export").strip())
    return (text or "export")[:60]


def export_reg(page, hive: str, key_path: str, suggested_name: str) -> None:
    """调用系统 reg.exe 导出指定键到 data/exports/*.reg（只读导出）。"""
    if not hive or not key_path:
        page.notify_info("无法导出", "该项没有可导出的注册表项。")
        return
    export_dir = os.path.join(paths.data_dir(), "exports")
    os.makedirs(export_dir, exist_ok=True)
    default_path = os.path.join(export_dir, _safe_filename(suggested_name) + ".reg")
    filename, _ = QFileDialog.getSaveFileName(
        page, "导出注册表项", default_path, "注册表文件 (*.reg)"
    )
    if not filename:
        return
    if not filename.lower().endswith(".reg"):
        filename += ".reg"
    full = full_key(hive, key_path)
    try:
        proc = subprocess.run(
            ["reg", "export", full, filename, "/y"],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001
        page.notify_error("导出失败", str(exc))
        return
    if proc.returncode == 0 and os.path.exists(filename):
        page.notify_success("已导出", f"已导出到：{filename}")
    else:
        page.notify_error("导出失败", (proc.stderr or proc.stdout or f"reg.exe 返回 {proc.returncode}").strip()[:200])
