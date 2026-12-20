"""导入 qfluentwidgets 时屏蔽其控制台推广输出。"""
import contextlib as _contextlib
import io as _io

with _contextlib.redirect_stdout(_io.StringIO()):
    import qfluentwidgets as _qfluentwidgets  # noqa: F401
