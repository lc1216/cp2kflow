"""CP2K Input Reference 层级抓取工具的离线回归测试。

这里不联网：用手工构造的 HTML 片段（结构和 manual.cp2k.org 生成的页面一致）
验证解析层。用 unittest 而不是 pytest —— 仓库的零依赖入口是
``python tests/run_tests.py``（见 tests/run_tests.py），本机没装 pytest 也能跑。

重点盯住几个踩过的坑：

* keyword 区块不能用 `<div ...>(.*?)</div>` 切 —— permalink 是嵌套 div，
  非贪婪匹配会提前收尾，导致 Type/Default 全丢；
* ``Usage`` 是这一段最后一项，终止符是 ``</p>`` 而不是 ``<br />``；
* 描述尾部的 ``<small>[Edit on GitHub]</small>`` 必须整个元素删掉，
  只删标签会留下一个孤立的 ``[``。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import cp2k_ref_hierarchy as H  # noqa: E402
from helpers import workdir  # noqa: E402

#: 结构照抄 SCF.html：Subsections + Keywords 列表（含粗体的常用参数）+ 详情
PAGE_HTML = """
<section class="tex2jax_ignore mathjax_ignore" id="scf">
<span id="cp2k-input-force-eval-dft-scf"></span><h1>SCF<a class="headerlink" href="#scf"></a></h1>
<p>Parameters needed to perform an SCF run.
<small>[<a class="reference external" href="https://github.com/cp2k/cp2k/blob/master/src/input_cp2k_scf.F#L94">Edit on GitHub</a>]</small></p>
<div class="toctree-wrapper compound">
<p class="caption" role="heading"><span class="caption-text">Subsections</span></p>
<ul>
<li class="toctree-l1"><a class="reference internal" href="SCF/MIXING.html">MIXING</a></li>
<li class="toctree-l1"><a class="reference internal" href="SCF/OT.html">OT</a></li>
</ul>
</div>
<section id="keywords">
<h2>Keywords<a class="headerlink" href="#keywords"></a></h2>
<ul class="simple">
<li><p><strong><a class="reference internal" href="#cp2k-input-force-eval-dft-scf-eps-scf"><span class="std std-ref">EPS_SCF</span></a></strong></p></li>
<li><p><a class="reference internal" href="#cp2k-input-force-eval-dft-scf-max-diis"><span class="std std-ref">MAX_DIIS</span></a></p></li>
</ul>
</section>
<section id="keyword-descriptions">
<h2>Keyword descriptions<a class="headerlink" href="#keyword-descriptions"></a></h2>
<p><a id='CP2K_INPUT.FORCE_EVAL.DFT.SCF.EPS_SCF'></a></p>
<div class="cp2k-input-keyword docutils container">
<h3 class="rubric" id="cp2k-input-force-eval-dft-scf-eps-scf">EPS_SCF</h3>
<div class="cp2k-input-keyword-permalink"><a class="headerlink" href="#CP2K_INPUT.FORCE_EVAL.DFT.SCF.EPS_SCF" title="Permalink to this keyword">&#128279;</a></div>
<p><strong>Type:</strong> real<br />
<strong>Default:</strong> 1.00000000E-005<br />
<strong>Usage:</strong> <em>EPS_SCF 1.e-6</em></p>
<p><strong>Description:</strong> Target convergence threshold for the inner SCF cycle.
<small>[<a class="reference external" href="https://github.com/cp2k/cp2k/blob/master/src/input_cp2k_scf.F#L100">Edit on GitHub</a>]</small></p>
<p><strong>Mentions:</strong> <a class="reference internal" href="../../../methods/dft/convergence.html">SCF convergence</a></p>
</div>
<p><a id='CP2K_INPUT.FORCE_EVAL.DFT.SCF.MAX_DIIS'></a></p>
<div class="cp2k-input-keyword docutils container">
<h3 class="rubric" id="cp2k-input-force-eval-dft-scf-max-diis">MAX_DIIS</h3>
<div class="cp2k-input-keyword-permalink"><a class="headerlink" href="#CP2K_INPUT.FORCE_EVAL.DFT.SCF.MAX_DIIS" title="Permalink to this keyword">&#128279;</a></div>
<p><strong>Type:</strong> integer<br />
<strong>Default:</strong> 4<br />
<strong>Usage:</strong> <em>MAX_DIIS 4</em></p>
<p><strong>Description:</strong> Maximum number of conventional DIIS subspace vectors to be used</p>
</div>
</section>
</section>
<footer><div class="rst-footer-buttons" role="navigation" aria-label="Footer">
<a href="../CP2K_INPUT.html" class="btn" rel="prev">Previous</a>
<a href="ATOM/AE_BASIS.html" class="btn" rel="next">Next</a>
</div></footer>
<p>&#169; Copyright 2000-2026, CP2K Developers. Built with Sphinx using a theme provided by Read the Docs.</p>
"""


def _sample_root() -> H.Section:
    """搭一棵小树，用来验证路径拼接与输出渲染。"""
    root = H.Section(name="CP2K_INPUT")
    fe = H.Section(name="FORCE_EVAL", parent_path="CP2K_INPUT", purpose="Force evaluation")
    dft = H.Section(name="DFT", parent_path="CP2K_INPUT.FORCE_EVAL")
    dft.keywords.append(H.Keyword(name="CUTOFF", dtype="real", default="400"))
    scf = H.Section(name="SCF", parent_path="CP2K_INPUT.FORCE_EVAL.DFT")
    scf.keywords.append(
        H.Keyword(
            name="EPS_SCF",
            dtype="real",
            default="1.0E-5",
            description="threshold",
            vital=True,
        )
    )
    dft.subsections.append(scf)
    fe.subsections.append(dft)
    root.subsections.append(fe)
    return root


def _indent(line: str) -> int:
    """返回"层级缩进"的显示列数，把 ⭐ 标记算作它实际占的 2 列。

    渲染时 keyword 行是 ``<缩进><标记><名字>``，标记对常用参数是 ``"⭐ "``、
    其它是 ``"  "``。``"⭐ "`` 只是 **1 个码点**却占 2 个显示列，如果直接数空格
    （或者在 ⭐ 处停下），星标行会比非星标行少数 1 列，看起来就像"缩进不一致"——
    这正是之前反复误判渲染逻辑的原因。这里把标记折算成 2 列。
    """
    stripped = line.lstrip(" ")
    if stripped.startswith("⭐"):
        # 12 个空格 + "⭐ " → 12 + 2 = 14 列
        return (len(line) - len(stripped)) + 2
    return len(line) - len(stripped)


class TestPageParsing(unittest.TestCase):
    def test_purpose_stops_before_edit_link(self):
        self.assertEqual(
            H.parse_purpose(PAGE_HTML), "Parameters needed to perform an SCF run."
        )

    def test_doc_id_extracted(self):
        self.assertEqual(H.parse_doc_id(PAGE_HTML), "cp2k-input-force-eval-dft-scf")

    def test_subsections_listed_in_order(self):
        self.assertEqual(
            H.split_subsections(PAGE_HTML),
            [("SCF/MIXING.html", "MIXING"), ("SCF/OT.html", "OT")],
        )

    def test_keyword_fields_parsed(self):
        """回归点：切块方式错了的话，这里 type/default/usage 会全是空串。"""
        kws = H.parse_keywords(PAGE_HTML, {"EPS_SCF"})
        self.assertEqual([k.name for k in kws], ["EPS_SCF", "MAX_DIIS"])

        eps = kws[0]
        self.assertEqual(eps.dtype, "real")
        self.assertEqual(eps.default, "1.00000000E-005")
        # Usage 以 </p> 收尾，不是 <br /> —— 早期版本这里解析不出来
        self.assertEqual(eps.usage, "EPS_SCF 1.e-6")
        self.assertTrue(eps.vital)

        diis = kws[1]
        self.assertEqual(diis.dtype, "integer")
        self.assertEqual(diis.default, "4")
        self.assertFalse(diis.vital)

    def test_description_has_no_edit_link_remnants(self):
        eps, diis = H.parse_keywords(PAGE_HTML, set())
        self.assertEqual(
            eps.description, "Target convergence threshold for the inner SCF cycle."
        )
        self.assertNotIn("Edit on GitHub", eps.description)
        self.assertNotIn("Mentions", eps.description)
        # 只删标签会留下孤立的 "["
        self.assertFalse(eps.description.endswith("["))
        self.assertEqual(
            diis.description,
            "Maximum number of conventional DIIS subspace vectors to be used",
        )

    def test_footer_never_leaks_into_last_keyword(self):
        """回归点：页面最后一个 keyword 曾把页脚 "Previous Next © Copyright" 全吞进描述。"""
        body = H.page_body(PAGE_HTML)
        self.assertNotIn("rst-footer-buttons", body)
        self.assertNotIn("Copyright", body)

        eps, diis = H.parse_keywords(PAGE_HTML, set())
        for kw in (eps, diis):
            self.assertNotIn("Copyright", kw.description)
            self.assertNotIn("Previous", kw.description)
            self.assertNotIn("Built with", kw.description)
            self.assertNotIn("Read the Docs", kw.description)

    def test_purpose_not_cut_off_by_inline_tags(self):
        """purpose 里可能有 <small>/<em> 等行内标签，不能在那里截断。"""
        html = PAGE_HTML.replace(
            "<p>Parameters needed to perform an SCF run.",
            "<p>Parameters needed to perform an <em>SCF</em> run now.",
        )
        self.assertEqual(
            H.parse_purpose(html), "Parameters needed to perform an SCF run now."
        )

    def test_resolve_href_handles_relative_links(self):
        self.assertEqual(
            H.resolve_href("CP2K_INPUT.html", "CP2K_INPUT/ATOM.html"),
            "CP2K_INPUT/ATOM.html",
        )
        # 手册真实写法：链接相对当前页目录，且带一层以父 section 命名的目录
        self.assertEqual(
            H.resolve_href("CP2K_INPUT/FORCE_EVAL/DFT/SCF.html", "SCF/OT.html"),
            "CP2K_INPUT/FORCE_EVAL/DFT/SCF/OT.html",
        )
        self.assertEqual(
            H.resolve_href("CP2K_INPUT/FORCE_EVAL/DFT/QS.html", "QS/XTB.html"),
            "CP2K_INPUT/FORCE_EVAL/DFT/QS/XTB.html",
        )
        self.assertEqual(
            H.resolve_href("CP2K_INPUT/GLOBAL.html", "GLOBAL/GRID.html"),
            "CP2K_INPUT/GLOBAL/GRID.html",
        )
        # 多级回退（手册里少见，但解析逻辑要正确）
        self.assertEqual(
            H.resolve_href("CP2K_INPUT/FORCE_EVAL/DFT/SCF.html", "../../GLOBAL.html"),
            "CP2K_INPUT/GLOBAL.html",
        )


class TestFetcherCache(unittest.TestCase):
    def setUp(self):
        # 用仓库自己的 tests/_tmp：系统临时目录在受限沙箱下不可写
        self._wd = workdir("cp2kref")
        self.tmp = Path(self._wd.__enter__())

    def tearDown(self):
        self._wd.__exit__(None, None, None)

    def test_offline_cache_hit_needs_no_network(self):
        rel = "CP2K_INPUT/FORCE_EVAL/DFT/SCF.html"
        cached = self.tmp / rel
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(PAGE_HTML, encoding="utf-8")

        fetcher = H.Fetcher(self.tmp, offline=True, workers=1)
        self.assertEqual(fetcher.fetch(rel), PAGE_HTML)
        self.assertEqual(fetcher.downloaded, 0)

    def test_offline_cache_miss_is_reported(self):
        fetcher = H.Fetcher(self.tmp, offline=True, workers=1)
        self.assertIsNone(fetcher.fetch("CP2K_INPUT/NOPE.html"))
        self.assertEqual(
            fetcher.failed["CP2K_INPUT/NOPE.html"], "offline cache miss"
        )


class TestTreeRendering(unittest.TestCase):
    def test_section_path_is_dotted(self):
        root = _sample_root()
        self.assertEqual(root.subsections[0].path, "CP2K_INPUT.FORCE_EVAL")
        self.assertEqual(
            root.subsections[0].subsections[0].subsections[0].path,
            "CP2K_INPUT.FORCE_EVAL.DFT.SCF",
        )

    def test_walk_stats_counts_sections_and_keywords(self):
        # 根 + FORCE_EVAL + DFT + SCF = 4 个 section，深度 4（根算第 1 层）
        self.assertEqual(H.walk_stats(_sample_root()), (4, 2, 4))

    def test_tree_indentation_reflects_nesting(self):
        lines = H.render_tree(_sample_root()).splitlines()
        fe = next(i for i, ln in enumerate(lines) if ln.strip() == "&FORCE_EVAL")
        dft = next(i for i, ln in enumerate(lines) if ln.strip() == "&DFT")
        scf = next(i for i, ln in enumerate(lines) if ln.strip() == "&SCF")
        # 子 section 缩进必须比父级深：这正是"包含关系"的可读形式
        self.assertLess(_indent(lines[fe]), _indent(lines[dft]))
        self.assertLess(_indent(lines[dft]), _indent(lines[scf]))

    def test_tree_marks_vital_keywords(self):
        text = H.render_tree(_sample_root())
        self.assertIn("⭐ EPS_SCF", text)

    def test_code_block_wraps_sections_with_end(self):
        text = H.render_code_block(_sample_root())
        self.assertIn("&FORCE_EVAL", text)
        self.assertIn("&END FORCE_EVAL", text)
        self.assertIn("&END SCF", text)
        # CUTOFF 属于 DFT，应排在 &DFT 之后、&SCF 之前
        self.assertLess(text.index("CUTOFF"), text.index("&SCF"))

    def test_json_output_roundtrips_and_keeps_hierarchy(self):
        back = json.loads(json.dumps(H.to_json_obj(_sample_root()), ensure_ascii=False))
        self.assertEqual(back["source"]["url"], f"{H.BASE_URL}/{H.ROOT_PAGE}")
        fe = back["sections"][0]
        self.assertEqual(fe["name"], "FORCE_EVAL")
        dft = fe["sections"][0]
        self.assertEqual(dft["keywords"][0]["name"], "CUTOFF")
        scf = dft["sections"][0]
        self.assertEqual(scf["path"], "CP2K_INPUT.FORCE_EVAL.DFT.SCF")
        self.assertTrue(scf["keywords"][0]["vital"])

    def test_json_carries_parent_path_for_dotted_names(self):
        """section 名字本身可能含点，父路径必须显式给出、不能靠切 path 反推。

        真实例子：SMEAGOL 下的 "BS.SUBSYSTEMSBOUNDARIES"。
        """
        root = H.Section(name="CP2K_INPUT")
        smeagol = H.Section(name="SMEAGOL", parent_path="CP2K_INPUT.FORCE_EVAL.DFT")
        dotted = H.Section(name="BS.SUBSYSTEMSBOUNDARIES", parent_path=smeagol.path)
        smeagol.subsections.append(dotted)
        root.subsections.append(smeagol)

        obj = H.to_json_obj(root)
        node = obj["sections"][0]["sections"][0]
        self.assertEqual(node["name"], "BS.SUBSYSTEMSBOUNDARIES")
        self.assertEqual(node["parent_path"], "CP2K_INPUT.FORCE_EVAL.DFT.SMEAGOL")
        self.assertEqual(
            node["path"], "CP2K_INPUT.FORCE_EVAL.DFT.SMEAGOL.BS.SUBSYSTEMSBOUNDARIES"
        )
        # 靠 rsplit(".") 反推会得到错误父级，这正是要 parent_path 的原因
        self.assertNotEqual(node["path"].rsplit(".", 1)[0], node["parent_path"])

    def test_outline_lists_only_sections_with_counts(self):
        text = H.render_outline(_sample_root())
        self.assertIn("CP2K_INPUT/", text)
        self.assertIn("&FORCE_EVAL", text)
        self.assertIn("&SCF", text)
        # 大纲不含参数名，只标数量
        self.assertNotIn("EPS_SCF", text)
        self.assertIn("1 个参数", text)

    def test_build_outputs_has_all_four_artifacts(self):
        out = H.build_outputs(_sample_root())
        self.assertEqual(set(out), {"outline", "tree", "code", "json"})
        data = json.loads(out["json"])
        self.assertEqual(data["sections"][0]["name"], "FORCE_EVAL")
        self.assertIn("&SCF", out["tree"])

    def test_tree_indentation_contract(self):
        """缩进必须严格、一致地体现嵌套关系。

        这里不写死"第几层正好几个空格"（排版微调就会把测试弄红），
        而是校验真正的契约：

        1. 每一层子 section 都比父 section 更深，且步长一致；
        2. 每个 keyword 都比它所属的 section 更深，且偏移量一致；
        3. keyword 的说明行比该 keyword 更深；
        4. 同一层的 section 缩进相同（层级是规整的，不是随手排的）。
        """
        lines = H.render_tree(_sample_root(), max_desc=220).splitlines()

        def find_sec(name):
            return next(ln for ln in lines if ln.strip() == name)

        def find_kw(name):
            return next(ln for ln in lines if name in ln and "[" in ln)

        fe_sec, dft_sec, scf_sec = find_sec("&FORCE_EVAL"), find_sec("&DFT"), find_sec("&SCF")
        cut, eps = find_kw("CUTOFF"), find_kw("EPS_SCF")

        # 1. 父子 section 严格加深，步长一致
        step1 = _indent(dft_sec) - _indent(fe_sec)
        step2 = _indent(scf_sec) - _indent(dft_sec)
        self.assertGreater(step1, 0)
        self.assertEqual(step1, step2, "section 每层的缩进步长必须一致")

        # 2. keyword 比所属 section 更深，且相对偏移一致
        off1 = _indent(cut) - _indent(dft_sec)
        off2 = _indent(eps) - _indent(scf_sec)
        self.assertGreater(off1, 0, "keyword 必须在所属 section 之下")
        self.assertGreater(off2, 0, "keyword 必须在所属 section 之下")
        self.assertEqual(off1, off2, "keyword 相对所属 section 的偏移必须一致")

        # 3. 说明行比 keyword 更深
        desc = lines[lines.index(eps) + 1]
        self.assertGreater(_indent(desc), _indent(eps), "说明行必须比 keyword 更深")

        # 4. section 的说明行与 keyword 同处一层
        fe_cmt = next(ln for ln in lines if ln.strip().startswith("# Force evaluation"))
        self.assertEqual(_indent(fe_cmt), _indent(dft_sec))

    def test_starred_and_plain_keyword_names_line_up(self):
        """⭐ 与替代它的两个空格等宽，所以两种行的名字列视觉上要对齐。"""
        lines = H.render_tree(_sample_root()).splitlines()
        starred = next(ln for ln in lines if "EPS_SCF" in ln and "[" in ln)
        plain = next(ln for ln in lines if "CUTOFF" in ln and "[" in ln)
        self.assertIn("⭐", starred)
        self.assertNotIn("⭐", plain)

        # 相对各自 section 缩进，名字起始列必须一致
        self.assertEqual(
            starred.index("EPS_SCF") - _indent(starred),
            plain.index("CUTOFF") - _indent(plain),
        )


class TestRealCacheIfPresent(unittest.TestCase):
    """本地跑过抓取后，顺带用真实页面校验解析不会退化。"""

    def _check(self, filename: str):
        candidates = list((ROOT / H.MIRROR_DIR).rglob(filename))
        if not candidates:
            self.skipTest(f"未抓取 HTML 缓存（先跑 tools/cp2k_ref_hierarchy.py）")
        html = candidates[0].read_text(encoding="utf-8")
        purpose, _subs, kws = H.parse_page(html)
        self.assertTrue(purpose, f"{filename} 的 section 说明为空")
        self.assertTrue(kws, f"{filename} 应至少解析出一个 keyword")
        for kw in kws:
            self.assertTrue(
                kw.dtype or kw.default or kw.description,
                f"{filename}:{kw.name} 三个字段全空，解析可能已失效",
            )

    def test_scf_page(self):
        self._check("SCF.html")

    def test_force_eval_page(self):
        self._check("FORCE_EVAL.html")


class TestEndToEndCrawl(unittest.TestCase):
    """整棵树的爬取（全离线，用合成镜像）。

    回归点：曾经只把顶层 section 入队、忘了挂到 root 上 —— BFS 照样解析了几千个
    页面，但最终渲染出来是空的。所以这里断言的是**渲染结果**，不是解析计数。
    """

    def setUp(self):
        self._wd = workdir("cp2kref-crawl")
        self.tmp = Path(self._wd.__enter__())
        self._write_mirror()

    def tearDown(self):
        self._wd.__exit__(None, None, None)

    def _write(self, rel: str, html: str):
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")

    def _write_mirror(self):
        self._write(
            "CP2K_INPUT.html",
            """
<h1>Input Reference<a class="headerlink" href="#input-reference"></a></h1>
<p>Top-level sections</p>
<ul>
<li class="toctree-l1"><a class="reference internal" href="CP2K_INPUT/ATOM.html">ATOM</a></li>
<li class="toctree-l1"><a class="reference internal" href="CP2K_INPUT/FORCE_EVAL.html">FORCE_EVAL</a></li>
</ul>
""",
        )
        # 顶层 ATOM：无子 section，一个 keyword
        self._write("CP2K_INPUT/ATOM.html", _page("cp2k-input-atom", "ATOM", [], [
            ("RUN_TYPE", "enum", "ENERGY", "RUN_TYPE ENERGY", "What to do"),
        ]))
        # 顶层 FORCE_EVAL → DFT → SCF，两层层级
        self._write("CP2K_INPUT/FORCE_EVAL.html", _page(
            "cp2k-input-force-eval", "FORCE_EVAL",
            ["DFT"],
            [("METHOD", "enum", "QS", "METHOD QS", "Method")],
        ))
        self._write("CP2K_INPUT/FORCE_EVAL/DFT.html", _page(
            "cp2k-input-force-eval-dft", "DFT",
            ["SCF"],
            [("CUTOFF", "real", "400", "CUTOFF 400", "Plane wave cutoff")],
        ))
        self._write("CP2K_INPUT/FORCE_EVAL/DFT/SCF.html", _page(
            "cp2k-input-force-eval-dft-scf", "SCF",
            [],
            [("EPS_SCF", "real", "1.0E-5", "EPS_SCF 1.e-6", "Threshold")],
        ))

    def _crawl(self) -> H.Section:
        fetcher = H.Fetcher(self.tmp, offline=True, workers=2)
        return H.crawl(fetcher, verbose=False)

    def test_root_children_are_attached_and_rendered(self):
        """顶层 section 必须真的挂在 root 上——这是渲染出内容的前提。"""
        root = self._crawl()
        self.assertEqual(
            [s.name for s in root.subsections], ["ATOM", "FORCE_EVAL"]
        )
        text = H.render_tree(root)
        for expected in ("&ATOM", "&FORCE_EVAL", "&DFT", "&SCF"):
            self.assertIn(expected, text)

    def test_nested_sections_are_reachable_from_root(self):
        root = self._crawl()
        sections, keywords, depth = H.walk_stats(root)
        # CP2K_INPUT + ATOM + FORCE_EVAL + DFT + SCF
        self.assertEqual(sections, 5)
        self.assertEqual(keywords, 4)
        self.assertEqual(depth, 4)

        fe = next(s for s in root.subsections if s.name == "FORCE_EVAL")
        dft = next(s for s in fe.subsections if s.name == "DFT")
        scf = next(s for s in dft.subsections if s.name == "SCF")
        self.assertEqual(scf.path, "CP2K_INPUT.FORCE_EVAL.DFT.SCF")
        self.assertEqual(scf.doc_id, "cp2k-input-force-eval-dft-scf")
        self.assertEqual([k.name for k in scf.keywords], ["EPS_SCF"])
        self.assertEqual(scf.keywords[0].default, "1.0E-5")
        self.assertEqual(dft.keywords[0].name, "CUTOFF")

    def test_json_output_is_not_empty(self):
        obj = H.to_json_obj(self._crawl())
        self.assertEqual([s["name"] for s in obj["sections"]], ["ATOM", "FORCE_EVAL"])


def _page(doc_id: str, name: str, subs: list, keywords: list) -> str:
    """拼一个结构逼真的 Input Reference 页面。

    手册的 Subsections 链接是**相对当前页面目录**、且写成 ``<名字>/<子名字>.html``
    （SCF.html 里是 ``SCF/OT.html``，不是 ``OT.html``）。这里照此生成，
    否则会验证出一个现实中不存在的解析路径。
    """
    sub_html = "".join(
        f'<li class="toctree-l1"><a class="reference internal" '
        f'href="{name}/{child}.html">{child}</a></li>'
        for child in subs
    )
    kw_items = []
    blocks = []
    for kw_name, dtype, default, usage, desc in keywords:
        kw_items.append(
            f'<li><p><a class="reference internal" href="#{doc_id}-{kw_name.lower()}">'
            f'<span class="std std-ref">{kw_name}</span></a></p></li>'
        )
        blocks.append(
            f"""
<div class="cp2k-input-keyword docutils container">
<h3 class="rubric" id="{doc_id}-{kw_name.lower()}">{kw_name}</h3>
<div class="cp2k-input-keyword-permalink"><a class="headerlink" href="#X">&#128279;</a></div>
<p><strong>Type:</strong> {dtype}<br />
<strong>Default:</strong> {default}<br />
<strong>Usage:</strong> <em>{usage}</em></p>
<p><strong>Description:</strong> {desc}
<small>[<a class="reference external" href="https://github.com/cp2k/cp2k">Edit on GitHub</a>]</small></p>
</div>
"""
        )
    subs_block = (
        '<div class="toctree-wrapper compound">\n'
        '<p class="caption" role="heading"><span class="caption-text">Subsections</span></p>\n'
        f"<ul>\n{sub_html}\n</ul>\n</div>\n"
        if subs
        else ""
    )
    return f"""
<section class="tex2jax_ignore" id="{name.lower()}">
<span id="{doc_id}"></span><h1>{name}<a class="headerlink" href="#{name.lower()}"></a></h1>
<p>{name} section purpose.
<small>[<a class="reference external" href="https://github.com/cp2k/cp2k">Edit on GitHub</a>]</small></p>
{subs_block}
<section id="keywords">
<h2>Keywords<a class="headerlink" href="#keywords"></a></h2>
<ul class="simple">
{"".join(kw_items) if kw_items else "<li><p>none</p></li>"}
</ul>
</section>
<section id="keyword-descriptions">
<h2>Keyword descriptions<a class="headerlink" href="#keyword-descriptions"></a></h2>
{"".join(blocks) if blocks else "<p>No keywords.</p>"}
</section>
</section>
"""


if __name__ == "__main__":
    unittest.main()
