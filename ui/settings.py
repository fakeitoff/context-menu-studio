"""应用设置（主题、默认作用域、窗口位置尺寸），保存在数据目录的 settings.json。"""
from __future__ import annotations

import json
import os

from cms import paths, registry

DEFAULTS = {
    "theme": "light",  # 仅 light（白色）| dark（黑色）两种，首次运行按系统明暗初始化
    "scope": "user",  # user | machine
    "window": None,  # {"x": int, "y": int, "w": int, "h": int, "maximized": bool}
}


def system_prefers_dark() -> bool:
    """读取 Windows「应用模式」当前是深色还是浅色。"""
    item = registry.get_value(
        "user",
        r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        "AppsUseLightTheme",
    )
    if item and isinstance(item[0], int):
        return item[0] == 0
    return False


class AppSettings:
    def __init__(self) -> None:
        self.path = paths.settings_path()
        self.data: dict = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        changed = False
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                for key in DEFAULTS:
                    if key in loaded:
                        self.data[key] = loaded[key]
        except Exception:
            pass
        # 兼容旧版本：主题只保留 light / dark 两种，旧的 auto 或非法值按系统当前明暗归一化
        if self.data.get("theme") not in ("light", "dark"):
            self.data["theme"] = "dark" if system_prefers_dark() else "light"
            changed = True
        if self.data.get("scope") not in ("user", "machine"):
            self.data["scope"] = "user"
            changed = True
        if not isinstance(self.data.get("window"), (dict, type(None))):
            self.data["window"] = None
            changed = True
        if changed:
            self.save()

    def save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def get(self, key: str, default=None):
        return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value) -> None:
        self.data[key] = value
        self.save()
