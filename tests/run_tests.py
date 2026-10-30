#!/usr/bin/env python
"""零依赖测试入口（本机没装 pytest 也能跑）。

用法:
    python tests/run_tests.py          # 简要
    python tests/run_tests.py -v       # 详细
    CP2KFLOW_KEEP_TMP=1 python tests/run_tests.py   # 保留临时工作区便于排查
"""

import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _p in (_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def main():
    import helpers
    helpers.cleanup_tmp_root()          # 只回收过期残留，不碰并行运行的目录          # 跑之前先清一次上次的残留
    suite = unittest.TestLoader().discover(_HERE, pattern="test_*.py", top_level_dir=_HERE)
    verbosity = 2 if ("-v" in sys.argv or "--verbose" in sys.argv) else 1
    # 用户级 profile 文件同样要隔离：测试一律不读真实 $XDG_CONFIG_HOME / %APPDATA% / ~/.config。
    with helpers.isolated_user_profiles():
        try:
            result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
        finally:
            if not helpers.cleanup_session_tmp():
                print("提示: tests/_tmp 未能完全清理（受限环境下属正常，已被 .gitignore 覆盖）")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
