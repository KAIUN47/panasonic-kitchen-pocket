"""让测试可以脱离 Home Assistant 直接导入集成的 api/const 模块。

集成的 __init__.py 依赖 homeassistant 包，这里用一个空壳包对象绕过它，
只把 api.py / const.py 按包内相对导入的方式加载进来。
"""
import sys
import types
from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "panasonic_rice_cooker"

_pkg = types.ModuleType("panasonic_rice_cooker")
_pkg.__path__ = [str(_PKG_DIR)]
sys.modules.setdefault("panasonic_rice_cooker", _pkg)
