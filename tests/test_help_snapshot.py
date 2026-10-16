"""帮助快照防漂移：docs/cli-help.txt 必须与实时菜单逐字节一致。

为什么需要这条测试：本会话多次出现"声称菜单未变、快照无需重生成"，
而磁盘上留下了过期快照（终验时实时 45 行 vs 快照 19 行）。
生成物不能靠声称，必须每次按内容比对。
"""

import contextlib
import io
import os
import unittest

from cli import clihelp

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOT = os.path.join(REPO_ROOT, "docs", "cli-help.txt")


def _live_menu():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        clihelp.print_help_menu()
    return buf.getvalue()


class HelpSnapshotTests(unittest.TestCase):
    def test_snapshot_matches_the_live_menu(self):
        with io.open(SNAPSHOT, encoding="utf-8") as fh:
            snapshot = fh.read()

        self.assertEqual(_live_menu(), snapshot,
                         "docs/cli-help.txt 与实时菜单不一致：改过帮助文案后请用 Python 重生成快照")

    def test_snapshot_is_utf8_without_bom_and_pure_lf(self):
        with open(SNAPSHOT, "rb") as fh:
            raw = fh.read()

        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "快照不应带 BOM")
        self.assertNotIn(b"\r\n", raw, "快照应为纯 LF")


if __name__ == "__main__":
    unittest.main()
