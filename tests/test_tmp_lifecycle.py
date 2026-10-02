"""tests/_tmp 生命周期回归：并行/嵌套跑测试时不得互相误删工作目录。

背景：此前 sessionstart/sessionfinish 都会 `rmtree(tests/_tmp)` 整棵树，
多个 pytest 同时跑（CI 分片、多终端、多个代理）时会互相删掉对方的工作目录，
表现为莫名其妙的 FileNotFoundError。现在的规矩是：
- 启动清扫只回收"属主不是自己、且超过 30 分钟没改动"的目录；
- 收尾只清本进程名下的目录，别人的与共享夹具（cp2k-data 等）一律不碰。
"""

import os
import time
import unittest

from helpers import TMP_ROOT, TMP_STALE_SECONDS, cleanup_session_tmp, cleanup_tmp_root

FOREIGN_PID = os.getpid() + 100000


def _make(name, age_seconds=0):
    os.makedirs(TMP_ROOT, exist_ok=True)
    path = os.path.join(TMP_ROOT, name)
    os.makedirs(path, exist_ok=True)
    # age_seconds=0 时也刷新 mtime：复用已存在的目录（如 cp2k-data）时，
    # 不能让它带着旧时间戳，否则会被过期回收规则误判
    stamp = time.time() - age_seconds
    os.utime(path, (stamp, stamp))
    return path


class StartupSweepTests(unittest.TestCase):
    def setUp(self):
        self._made = []

    def tearDown(self):
        for path in self._made:
            if os.path.exists(path):
                os.remove(os.path.join(path, "x")) if os.path.exists(os.path.join(path, "x")) else None
                os.rmdir(path) if not os.listdir(path) else None

    def test_recent_foreign_workdir_is_never_reaped(self):
        fresh = _make("case-%d-1" % FOREIGN_PID)          # 别的进程刚建的
        self._made.append(fresh)

        cleanup_tmp_root()

        self.assertTrue(os.path.exists(fresh), "并行运行中的工作目录被误删了")

    def test_stale_foreign_workdir_is_reaped(self):
        stale = _make("case-%d-2" % FOREIGN_PID, age_seconds=TMP_STALE_SECONDS + 60)
        self._made.append(stale)

        cleanup_tmp_root()

        self.assertFalse(os.path.exists(stale), "过期残留没有被回收")

    def test_shared_fixture_dirs_are_left_alone_while_fresh(self):
        """cp2k-data 这类无属主共享夹具：新鲜时不许删（别的进程可能正在用）。"""
        shared = _make("cp2k-data")
        self._made.append(shared)

        cleanup_tmp_root()

        self.assertTrue(os.path.exists(shared))

    def test_keep_tmp_env_disables_the_sweep(self):
        fresh = _make("case-%d-3" % FOREIGN_PID, age_seconds=TMP_STALE_SECONDS + 60)
        self._made.append(fresh)
        os.environ["CP2KFLOW_KEEP_TMP"] = "1"
        try:
            self.assertFalse(cleanup_tmp_root())
        finally:
            del os.environ["CP2KFLOW_KEEP_TMP"]

        self.assertTrue(os.path.exists(fresh))
        os.rmdir(fresh)


class SessionCleanupTests(unittest.TestCase):
    def test_own_workdir_is_removed_and_foreign_survives(self):
        mine = _make("mine-%d-7" % os.getpid())
        other = _make("other-%d-8" % FOREIGN_PID)

        cleanup_session_tmp()

        self.assertFalse(os.path.exists(mine), "本次运行的目录没被清掉")
        self.assertTrue(os.path.exists(other), "收了别人的目录")
        os.rmdir(other)

    def test_shared_fixture_is_not_removed_at_session_end(self):
        shared = _make("cp2k-data")

        cleanup_session_tmp()

        self.assertTrue(os.path.exists(shared), "共享夹具被收尾清掉了")
        # 该目录里可能已有其它测试写入的夹具文件，必须 rmtree（rmdir 只能删空目录）
        import shutil
        shutil.rmtree(shared, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
