"""pytest 兼容层：保证无论从哪个目录调用，都能 import 到仓库模块与 tests.helpers。

同时负责测试临时工作区（tests/_tmp）的生命周期：
跑之前清一次、跑完再清一次，避免每次运行都在仓库里留下夹具目录。
CP2KFLOW_KEEP_TMP=1 时两处都跳过，便于保留现场排查。
"""

import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

for _p in (_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)


@pytest.fixture(autouse=True)
def _isolated_local_profile_files():
    """每个用例都隔离"用户级 profile 文件"：绝不读写真实配置目录。"""
    from helpers import isolated_user_profiles

    with isolated_user_profiles():
        yield


def pytest_sessionstart(session):
    try:
        from helpers import cleanup_tmp_root
        cleanup_tmp_root()
    except Exception:
        pass


def pytest_sessionfinish(session, exitstatus):
    try:
        from helpers import cleanup_session_tmp
        cleanup_session_tmp()          # 只清本次运行自己的目录，不碰并行运行者
    except Exception:
        pass
