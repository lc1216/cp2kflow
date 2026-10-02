"""pytest 兼容层：保证无论从哪个目录调用，都能 import 到仓库模块与 tests.helpers。"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

for _p in (_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
