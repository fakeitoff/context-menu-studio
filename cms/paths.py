"""应用数据目录与资源路径。

所有运行数据（settings.json / history.json / backups 导出）统一存放在
「程序所在目录/data」下，不写入系统用户目录（C:\\Users\\...\\AppData）。
"""
from __future__ import annotations

import os
import sys


def program_dir() -> str:
    """程序所在目录：源码运行时为项目根目录，打包后为 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def project_root() -> str:
    """只读资源（assets 等）所在目录；打包后指向解包临时目录。"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS  # type: ignore[attr-defined]
    return program_dir()


def resource_path(*parts: str) -> str:
    return os.path.join(project_root(), *parts)


def data_dir() -> str:
    """程序目录下的 data 文件夹（自动创建）；可用 CMS_DATA_DIR 覆盖（测试/便携场景）。"""
    override = os.environ.get("CMS_DATA_DIR")
    path = override if override else os.path.join(program_dir(), "data")
    os.makedirs(path, exist_ok=True)
    return path


def history_path() -> str:
    return os.path.join(data_dir(), "history.json")


def settings_path() -> str:
    return os.path.join(data_dir(), "settings.json")


def backups_dir() -> str:
    """导出的备份记录默认存放目录：data/backups。"""
    path = os.path.join(data_dir(), "backups")
    os.makedirs(path, exist_ok=True)
    return path
