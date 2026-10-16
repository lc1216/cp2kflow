"""requirements.txt 必须保持"薄片"形态：依赖只在 pyproject.toml 声明一处。

为什么需要这条测试：本仓库曾把 numpy / scipy / ase 同时写在
`pyproject.toml [project] dependencies` 与 `requirements.txt` 里，两处版本号当时一致，
但没有任何机制保证它们不漂移。现在 requirements.txt 只做 `-e .`（转调 pyproject），
依赖声明唯一化；本测试防止有人再把版本号抄回来。
"""

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIREMENTS = os.path.join(REPO_ROOT, "requirements.txt")
PYPROJECT = os.path.join(REPO_ROOT, "pyproject.toml")

#: 形如 numpy>=1.24 / ase==3.22 / scipy~=1.10 的依赖行
PIN = re.compile(r"^\s*[A-Za-z][A-Za-z0-9._-]*\s*(==|>=|<=|~=|!=|>|<)")


class RequirementsFileIsAThinShimTests(unittest.TestCase):
    def _body_lines(self):
        with open(REQUIREMENTS, encoding="utf-8") as fh:
            return [l.rstrip("\n") for l in fh if l.strip() and not l.lstrip().startswith("#")]

    def test_no_dependency_pins_are_duplicated_here(self):
        pinned = [l for l in self._body_lines() if PIN.match(l)]

        self.assertEqual(pinned, [],
                         f"依赖应在 pyproject.toml 声明一次，requirements.txt 不该再列版本: {pinned}")

    def test_it_delegates_to_the_project_metadata(self):
        body = [l.strip() for l in self._body_lines()]

        self.assertTrue(any(l in ("-e .", "-e ./", ".") for l in body),
                        f"requirements.txt 应转调 pyproject（-e .），实际内容: {body}")

    def test_pyproject_still_declares_the_runtime_dependencies(self):
        with open(PYPROJECT, encoding="utf-8") as fh:
            text = fh.read()

        for name in ("numpy", "scipy", "ase"):
            self.assertIn(name, text, f"pyproject.toml 必须仍然声明 {name}")


if __name__ == "__main__":
    unittest.main()
