"""抓取并整理 CP2K Input Reference 的层级结构。

用途
----
CP2K 官方手册（https://manual.cp2k.org/trunk/CP2K_INPUT.html）把输入参数组织成
一棵树：每个 *section*（如 ``FORCE_EVAL`` / ``DFT`` / ``SCF``）下面既有子 section，
也有 *keyword*（如 ``EPS_SCF``）。本脚本把这棵树抓下来，输出到仓库根目录的
``cp2k_input_params/``（可用 ``--outdir`` 改）：

* ``CP2K_INPUT_OUTLINE.txt``        —— 只有 section 的骨架大纲（谁包含谁）
* ``CP2K_INPUT_REFERENCE.txt``      —— 纯文本层级树（section + keyword，含类型/默认值/用法）
* ``CP2K_INPUT_CODE_BLOCK.txt``     —— 缩进式 &SECTION ... &END 块骨架
* ``CP2K_INPUT_REFERENCE.json``     —— 机器可读的同一棵树（便于生成 UI/schema）

设计取舍
--------
1. **层级以页面自带的 Subsections 为准**，不用侧边栏：侧边栏是全站导航，
   混入了 Methods/Technologies 等非 Input Reference 页面。
2. **HTML 落盘缓存**（``_cp2k_mirror/``），重跑不重复请求，结果可复现；
   加 ``--offline`` 可完全走缓存。
3. 只依赖标准库（和仓库其余部分一致，见 ``requirements.txt``），
   解析用正则而非 bs4 —— 手册的 HTML 由 CP2K 自己的工具生成，结构非常稳定。

用法
----
    python tools/cp2k_ref_hierarchy.py                 # 增量抓取 + 重新生成
    python tools/cp2k_ref_hierarchy.py --offline       # 只用缓存
    python tools/cp2k_ref_hierarchy.py --recon         # 只数页面、打印统计
    python tools/cp2k_ref_hierarchy.py --outdir cp2k_input_params  # 指定输出目录
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path

BASE_URL = "https://manual.cp2k.org/trunk"
ROOT_PAGE = "CP2K_INPUT.html"  # 顶层入口（不在 CP2K_INPUT/ 目录下）
MIRROR_DIR = "_cp2k_mirror"
USER_AGENT = "cp2kflow-ui-doc-tools/1.0 (+hierarchy extractor)"

DEFAULT_WORKERS = 6
DEFAULT_RETRIES = 4


# --------------------------------------------------------------------------- #
# 抓取层
# --------------------------------------------------------------------------- #
class Fetcher:
    """带磁盘缓存的 HTTP 取页器：同一 URL 只下载一次。

    服务器对手册站点的并发比较敏感（12 并发时会随机出现 SSL EOF），
    所以这里：默认 6 并发、每个请求之间加节流、退避重试，并且失败页会
    在整轮结束后自动再试一遍（``retry_failed``）。
    """

    def __init__(
        self,
        root: Path,
        offline: bool = False,
        workers: int = DEFAULT_WORKERS,
        delay: float = 0.05,
    ) -> None:
        self.root = root
        self.offline = offline
        self.workers = workers
        self.delay = delay
        self.ctx = ssl._create_unverified_context()
        self.downloaded = 0
        self.cache_hits = 0
        self.failed: dict[str, str] = {}
        self._lock = threading.Lock()
        self._last_request = 0.0

    def cache_path(self, rel: str) -> Path:
        """``CP2K_INPUT/FORCE_EVAL/DFT/SCF.html`` → 缓存文件路径。"""
        return self.root / rel.replace("/", os.sep)

    def _throttle(self) -> None:
        """全局最小的请求间隔，避免把并发打满。"""
        with self._lock:
            wait = self.delay - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

    def fetch(self, rel: str, attempts: int = DEFAULT_RETRIES) -> str | None:
        """取一个页面（rel 是相对 trunk 的路径）。命中缓存则不联网。"""
        path = self.cache_path(rel)
        if path.is_file():
            with self._lock:
                self.cache_hits += 1
            return path.read_text(encoding="utf-8", errors="replace")
        if self.offline:
            self.failed[rel] = "offline cache miss"
            return None

        url = f"{BASE_URL}/{rel}"
        last_err = ""
        for attempt in range(attempts):
            self._throttle()
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=60, context=self.ctx) as resp:
                    raw = resp.read()
                text = raw.decode("utf-8", "replace")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                with self._lock:
                    self.downloaded += 1
                    self.failed.pop(rel, None)
                return text
            except urllib.error.HTTPError as exc:
                last_err = f"HTTP {exc.code}"
                if exc.code in (404, 410):
                    break
                time.sleep(2.0 * (attempt + 1))
            except Exception as exc:  # noqa: BLE001 —— 网络异常种类多，统一重试
                last_err = f"{type(exc).__name__}: {exc}"
                time.sleep(2.0 * (attempt + 1))
        self.failed[rel] = last_err
        return None

    def fetch_many(self, rels: list[str]) -> dict[str, str]:
        """并发取多页；返回 rel → html（失败的不在结果里）。"""
        out: dict[str, str] = {}
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            for rel, html in zip(rels, pool.map(self.fetch, rels)):
                if html is not None:
                    out[rel] = html
        return out


# --------------------------------------------------------------------------- #
# 解析层
# --------------------------------------------------------------------------- #
@dataclass
class Keyword:
    name: str
    dtype: str = ""
    default: str = ""
    usage: str = ""
    description: str = ""
    #: 手册把常改的参数用粗体标出（<strong> 包住的 keyword 名）
    vital: bool = False


@dataclass
class Section:
    name: str
    parent_path: str = ""          # 形如 CP2K_INPUT.FORCE_EVAL.DFT
    doc_id: str = ""               # 形如 cp2k-input-force-eval-dft-scf
    purpose: str = ""
    subsections: list["Section"] = field(default_factory=list)
    keywords: list[Keyword] = field(default_factory=list)

    @property
    def path(self) -> str:
        return f"{self.parent_path}.{self.name}" if self.parent_path else self.name


RE_SUBSEC = re.compile(
    r'<li class="toctree-l1"><a class="reference internal" href="([^"]+)">([^<]+)</a>',
    re.S,
)
RE_VITAL = re.compile(
    r'<li><p><strong><a class="reference internal" href="#([^"]+)">'
    r'<span class="std std-ref">([^<]+)</span>',
    re.S,
)
RE_PLAIN_KEY = re.compile(
    r'<li><p><a class="reference internal" href="#([^"]+)">'
    r'<span class="std std-ref">([^<]+)</span>',
    re.S,
)
# 注意：不能用 `<div class="cp2k-input-keyword ...">(.*?)</div>` 来切块 ——
# permalink 是嵌套的 div，非贪婪匹配会在那里就收尾。改用每个 keyword 的
# <h3 class="rubric"> 标题作锚点，切到下一个标题为止。
RE_KEY_HEAD = re.compile(
    r'<h3 class="rubric" id="[^"]*">([^<]+)</h3>', re.S
)
# Usage 是这一段里最后一项，后面跟 </p> 而不是 <br />，所以两种终止符都要收。
RE_STRONG_FIELD = re.compile(r"<strong>([^<]+):</strong>\s*(.*?)(?:<br\s*/?>|</p>)", re.S)
RE_DESC = re.compile(r"<strong>Description:</strong>\s*(.*)", re.S)
RE_SMALL = re.compile(r"<small>.*?</small>", re.S)
RE_PURPOSE = re.compile(
    r"<h1>[^<]*<a class=\"headerlink\".*?</h1>\s*(?:<p>)?(.*?)</p>", re.S
)


def _clean(text: str) -> str:
    """去标签、解实体、压缩空白。"""
    text = re.sub(r"<[^>]+>", "", text)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def page_body(html: str) -> str:
    """截掉文章正文之外的内容（页脚导航、版权行）。

    手册每页正文末尾是 ``<footer><div class="rst-footer-buttons" ...>Previous / Next``，
    后面还跟着 "© Copyright ... Built with Sphinx"。如果不先砍掉，页面上**最后一个**
    keyword 的 Description 会把这一整段页脚吞进去（曾经就这么错过）。
    同时从 ``itemprop="articleBody"`` 开始切，避免正文前面的侧边栏干扰。
    """
    start = html.find('itemprop="articleBody"')
    body = html[start:] if start >= 0 else html
    for marker in ("<footer>", '<div class="rst-footer-buttons"'):
        cut = body.find(marker)
        if cut >= 0:
            body = body[:cut]
    return body


def split_subsections(html: str) -> list[tuple[str, str]]:
    """取出页面 Subsections 区块里的 (相对链接, 名称)。"""
    body = page_body(html)
    start = body.find("Subsections")
    if start < 0:
        return []
    end = body.find('<section id="keywords"', start)
    if end < 0:
        end = body.find("Keyword descriptions", start)
    if end < 0:
        end = start + 40000
    return [(href, _clean(name)) for href, name in RE_SUBSEC.findall(body[start:end])]


def parse_keywords(html: str, vital_names: set[str]) -> list[Keyword]:
    """解析 Keyword descriptions 区块。

    以 ``<h3 class="rubric">`` 标题为锚点切片，每片内再取 Type/Default/Usage/Description。
    """
    body = page_body(html)
    start = body.find("Keyword descriptions")
    body = body[start:] if start >= 0 else body

    heads = list(RE_KEY_HEAD.finditer(body))
    keywords: list[Keyword] = []
    for idx, head in enumerate(heads):
        end = heads[idx + 1].start() if idx + 1 < len(heads) else len(body)
        block = body[head.end() : end]

        kw = Keyword(name=_clean(head.group(1)))
        for fname, fval in RE_STRONG_FIELD.findall(block):
            label = _clean(fname).lower()
            value = _clean(fval)
            if label == "type":
                kw.dtype = value
            elif label == "default":
                kw.default = value
            elif label == "usage":
                kw.usage = value
        dm = RE_DESC.search(block)
        if dm:
            desc = dm.group(1)
            # 砍掉尾部的 "Mentions:" 与 "<small>[Edit on GitHub]</small>"：
            # 只删标签会留下 "["，所以连整个 <small> 元素一起去掉。
            desc = desc.split("<strong>Mentions:</strong>")[0]
            desc = RE_SMALL.sub("", desc)
            kw.description = _clean(desc)
        kw.vital = kw.name in vital_names
        keywords.append(kw)
    return keywords


def parse_purpose(html: str) -> str:
    """页面第一段通常是该 section 的一句话说明。"""
    body = page_body(html)
    m = RE_PURPOSE.search(body)
    if not m:
        return ""
    text = _clean(m.group(1))
    return text.split("[Edit on GitHub]")[0].strip()


def parse_doc_id(html: str) -> str:
    m2 = re.search(r'<span id="(cp2k-input-[^"]+)"></span>', html)
    return m2.group(1) if m2 else ""


def parse_page(html: str) -> tuple[str, list[tuple[str, str]], list[Keyword]]:
    body = page_body(html)
    vital = {name for _, name in RE_VITAL.findall(body)}
    return parse_purpose(html), split_subsections(html), parse_keywords(html, vital)


# --------------------------------------------------------------------------- #
# 爬取层
# --------------------------------------------------------------------------- #
def resolve_href(current_rel: str, href: str) -> str:
    """把页面里的相对链接解析成相对 trunk 的路径。

    CP2K 手册的 Subsections 链接是**相对当前页面所在目录**、且写成
    ``<名字>/<子名字>.html``：``CP2K_INPUT/FORCE_EVAL/DFT/SCF.html`` 里指向 OT
    的链接是 ``SCF/OT.html``（不是 ``OT.html``，也不是 ``FORCE_EVAL/DFT/SCF/OT.html``）。
    所以只要按当前目录 join 就行；但它**不是**站点根相对，别按根去解。
    """
    base = os.path.dirname(current_rel)
    joined = os.path.normpath(os.path.join(base, href)) if base else os.path.normpath(href)
    return joined.replace(os.sep, "/")


class Crawler:
    """BFS 遍历 Input Reference 树。"""

    def __init__(self, fetcher: Fetcher, verbose: bool = True) -> None:
        self.fetcher = fetcher
        self.verbose = verbose
        self.pages_parsed = 0
        self.failed_nodes: list[tuple[str, Section]] = []

    def absorb(self, rel: str, node: Section, html: str, queue: deque) -> None:
        """把一个页面的解析结果填进节点，并把子 section 入队。"""
        self.pages_parsed += 1
        node.doc_id = parse_doc_id(html)
        _purpose, subs, kws = parse_page(html)
        node.purpose = _purpose
        node.keywords = kws
        for href, name in subs:
            child = Section(name=name, parent_path=node.path)
            node.subsections.append(child)
            queue.append((resolve_href(rel, href), child))

    def run(self) -> Section:
        fetcher = self.fetcher
        root = Section(name="CP2K_INPUT", purpose="CP2K input file top level")

        root_html = fetcher.fetch(ROOT_PAGE)
        if root_html is None:
            sys.exit(f"无法获取根页面 {ROOT_PAGE}: {fetcher.failed.get(ROOT_PAGE)}")

        # 顶层 section 列表来自根页面的 "Top-level sections" 区块
        top = re.search(r"Top-level sections(.*?)</ul>", root_html, re.S)
        seeds = [(h, _clean(n)) for h, n in RE_SUBSEC.findall(top.group(1))] if top else []

        queue: deque[tuple[str, Section]] = deque()
        for href, name in seeds:
            child = Section(name=name, parent_path="CP2K_INPUT")
            # 关键：必须挂到 root 上。只入队不挂树的话，BFS 照样跑完、
            # 页面照样解析，但最后渲染出来的 root 是空的（曾经就这么错过）。
            root.subsections.append(child)
            queue.append((resolve_href(ROOT_PAGE, href), child))

        # 第一轮：并发 BFS
        while queue:
            batch = [queue.popleft() for _ in range(min(len(queue), fetcher.workers * 4))]
            htmls = fetcher.fetch_many([rel for rel, _ in batch])
            for rel, node in batch:
                html = htmls.get(rel)
                if html is None:
                    if self.verbose:
                        print(f"  ! skip {rel}: {fetcher.failed.get(rel)}", file=sys.stderr)
                    self.failed_nodes.append((rel, node))
                    continue
                self.absorb(rel, node, html, queue)
                if self.verbose and self.pages_parsed % 200 == 0:
                    print(
                        f"  ... {self.pages_parsed} pages parsed, queue={len(queue)}",
                        file=sys.stderr,
                    )

        # 第二轮：失败的页面放慢节奏重试，尽量不丢子树
        if self.failed_nodes and not fetcher.offline:
            print(f"重试 {len(self.failed_nodes)} 个失败页面 ...", file=sys.stderr)
            retry_fetcher = Fetcher(
                fetcher.root, offline=False, workers=1, delay=0.5
            )
            for rel, node in self.failed_nodes:
                html = retry_fetcher.fetch(rel, attempts=5)
                if html is None:
                    continue
                self.absorb(rel, node, html, queue)
            self.failed_nodes = [
                (rel, node)
                for rel, node in self.failed_nodes
                if rel in retry_fetcher.failed
            ]
            fetcher.failed = dict(retry_fetcher.failed)
            fetcher.downloaded += retry_fetcher.downloaded
            fetcher.cache_hits += retry_fetcher.cache_hits
            while queue:
                rel, node = queue.popleft()
                html = retry_fetcher.fetch(rel, attempts=5)
                if html is None:
                    continue
                self.absorb(rel, node, html, queue)

        return root


def crawl(fetcher: Fetcher, recon_only: bool = False, verbose: bool = True) -> Section:
    """BFS 遍历 Input Reference 树，返回根节点。"""
    crawler = Crawler(fetcher, verbose=verbose)
    root = crawler.run()
    pages_parsed = crawler.pages_parsed

    if recon_only:
        n_sections, n_keywords, max_depth = walk_stats(root)
        print(f"顶层 section: {len(root.subsections)}")
        print(f"section 总数: {n_sections}")
        print(f"keyword 总数: {n_keywords}")
        print(f"最大深度: {max_depth}")
        print(f"下载 {fetcher.downloaded} 页, 缓存命中 {fetcher.cache_hits} 页, 失败 {len(fetcher.failed)} 页")
        for rel, err in list(fetcher.failed.items())[:20]:
            print(f"  FAIL {rel}: {err}")
    return root


def walk_stats(node: Section) -> tuple[int, int, int]:
    sections = 1
    keywords = len(node.keywords)
    depth = 1
    for child in node.subsections:
        s, k, d = walk_stats(child)
        sections += s
        keywords += k
        depth = max(depth, d + 1)
    return sections, keywords, depth


# --------------------------------------------------------------------------- #
# 输出层
# --------------------------------------------------------------------------- #
BAR = "=" * 78

# render_tree 的缩进约定（测试与校验工具都按这几个值判断层级是否完好）：
#   section 行                  = TXT_SECTION_STEP * depth
#   section 说明行 / keyword 行 = section + TXT_KEYWORD_OFFSET
#   keyword 描述行              = keyword + TXT_DESC_OFFSET
# TXT_KEYWORD_OFFSET 取 4：keyword 的标记列（"⭐ " 或 "  "）再占 2 列，
# 所以名字起始列 = section + 6。改这里要同步跑
# tests/test_cp2k_ref_hierarchy.py 的缩进契约测试。
TXT_SECTION_STEP = 4
TXT_KEYWORD_OFFSET = 4
TXT_DESC_OFFSET = 4


def render_tree(root: Section, max_desc: int = 0) -> str:
    """纯文本层级树。

    缩进约定（校验工具与测试都依赖）：
    section 缩进 ``4*depth``；其下 keyword 与 section 说明行都缩进 ``+4``；
    keyword 的描述再 ``+4``。这样每一层的相对关系完全一致。
    """
    lines: list[str] = []
    lines.append(BAR)
    lines.append("CP2K Input Reference — 层级结构（section / keyword 包含关系）")
    lines.append("来源: https://manual.cp2k.org/trunk/CP2K_INPUT.html")
    lines.append("图例: &SECTION 是输入块；不带 & 的条目是 keyword（参数）")
    lines.append("      ⭐ = 手册标注为常用/重要的参数")
    lines.append(BAR)
    lines.append("")

    def emit(node: Section, depth: int, is_root: bool = False) -> None:
        # 缩进基准：section 自身 4*depth。
        #   - section 的说明行与 keyword 都落在 +4；
        #   - keyword 的标记列宽 2，名字从此 +6 开始（⭐ 与两个空格等宽，所以对齐）；
        #   - keyword 描述再 +4。
        # 这样每一层的相对关系完全一致，校验工具与测试都按这个约定解析。
        indent = "    " * depth
        kw_base = indent + "    "
        desc_base = kw_base + "    "
        if is_root:
            lines.append(f"{node.name}/")
        else:
            lines.append(f"{indent}&{node.name}")
            if node.purpose:
                lines.append(f"{kw_base}# {node.purpose}")
        for kw in node.keywords:
            # 标记列固定两列宽（⭐+空格 或 两个空格），名字才不会因有没有星而错位
            mark = "⭐ " if kw.vital else "  "
            meta = kw.dtype or "?"
            if kw.default:
                meta += f", default: {kw.default}"
            if kw.usage:
                meta += f", usage: {kw.usage}"
            lines.append(f"{kw_base}{mark}{kw.name:<32} [{meta}]")
            if max_desc and kw.description:
                text = kw.description
                if len(text) > max_desc:
                    text = text[: max_desc - 1].rstrip() + "…"
                lines.append(f"{desc_base}{text}")
        for child in node.subsections:
            emit(child, depth + 1)

    for child in root.subsections:
        emit(child, 0)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_outline(root: Section) -> str:
    """只列 section 的骨架大纲：最适合一眼看清"谁包含谁"。"""
    lines: list[str] = [
        BAR,
        "CP2K INPUT 大纲（只看 section 的包含关系，不含具体参数）",
        "来源: https://manual.cp2k.org/trunk/CP2K_INPUT.html",
        "完整版（含每个参数的 type/default/说明）见 CP2K_INPUT_REFERENCE.txt",
        BAR,
        "",
        "CP2K_INPUT/",
    ]

    def emit(node: Section, depth: int) -> None:
        indent = "  " * depth
        suffix = ""
        if node.keywords:
            suffix = f"  ({len(node.keywords)} 个参数)"
        if node.subsections:
            suffix += f"  → {len(node.subsections)} 个子段"
        lines.append(f"{indent}&{node.name}{suffix}")
        for child in node.subsections:
            emit(child, depth + 1)

    for child in root.subsections:
        emit(child, 0)
    return "\n".join(lines).rstrip() + "\n"


def render_code_block(root: Section, with_keywords: bool = True) -> str:
    """缩进式 CP2K 输入骨架：&SECTION / &END SECTION。"""
    lines: list[str] = []
    lines.append("! CP2K 输入文件骨架 —— 由 Input Reference 层级生成")
    lines.append("! &SECTION 之间的嵌套关系即参数归属；行尾注释为关键默认值")
    lines.append("")

    def emit(node: Section, depth: int) -> None:
        pad = "  " * depth
        lines.append(f"{pad}&{node.name}")
        for kw in node.keywords:
            if not with_keywords:
                continue
            note = f"  ! default: {kw.default}" if kw.default else ""
            lines.append(f"{pad}  {kw.name}{note}")
        for child in node.subsections:
            emit(child, depth + 1)
        lines.append(f"{pad}&END {node.name}")
        lines.append("")

    for child in root.subsections:
        emit(child, 0)
    return "\n".join(lines).rstrip() + "\n"


def to_json_obj(root: Section) -> dict:
    def conv(node: Section) -> dict:
        return {
            "name": node.name,
            "path": node.path,
            # 显式记下父路径：section 名字本身可能含点（如 SMEAGOL 下的
            # "BS.SUBSYSTEMSBOUNDARIES"），靠切 path 反推父级会丢信息。
            "parent_path": node.parent_path,
            "doc_id": node.doc_id,
            "purpose": node.purpose,
            "keywords": [
                {
                    "name": kw.name,
                    "type": kw.dtype,
                    "default": kw.default,
                    "usage": kw.usage,
                    "vital": kw.vital,
                    "description": kw.description,
                }
                for kw in node.keywords
            ],
            "sections": [conv(c) for c in node.subsections],
        }

    source = {
        "url": f"{BASE_URL}/{ROOT_PAGE}",
        "generated_by": "tools/cp2k_ref_hierarchy.py",
    }
    return {"source": source, "sections": [conv(c) for c in root.subsections]}


#: 产物输出目录（相对仓库根）。生成与校验都从这里取，避免两边写死不一致。
OUTDIR = "cp2k_input_params"

#: 三个产物共用的文件名，生成与校验都从这里取，避免两边写死不一致
OUTPUT_FILES = {
    "outline": "CP2K_INPUT_OUTLINE.txt",
    "tree": "CP2K_INPUT_REFERENCE.txt",
    "code": "CP2K_INPUT_CODE_BLOCK.txt",
    "json": "CP2K_INPUT_REFERENCE.json",
}


def build_outputs(root: Section, with_descriptions: bool = True) -> dict[str, str]:
    """由层级树生成各份产物文本（不落盘）。

    单独抽出来是为了让校验工具能用同一份代码重算一遍，再和磁盘上的文件比对 ——
    这样"文件是不是当前代码生成的"这件事变成可验证的，而不是靠肉眼看格式。
    """
    obj = to_json_obj(root)
    return {
        "outline": render_outline(root),
        "tree": render_tree(root, max_desc=220 if with_descriptions else 0),
        "code": render_code_block(root),
        "json": json.dumps(obj, ensure_ascii=False, indent=1),
    }


def write_outputs(root: Section, outdir: Path, with_descriptions: bool = True) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    for key, text in build_outputs(root, with_descriptions).items():
        (outdir / OUTPUT_FILES[key]).write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 CP2K Input Reference 层级结构")
    parser.add_argument("--outdir", default=OUTDIR, help=f"输出目录（默认 {OUTDIR}）")
    parser.add_argument("--mirror", default=MIRROR_DIR, help="HTML 缓存目录")
    parser.add_argument("--offline", action="store_true", help="只用缓存，不联网")
    parser.add_argument("--recon", action="store_true", help="只统计，不写文件")
    parser.add_argument("--no-descriptions", action="store_true", help="树里不带 keyword 描述")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发抓取数")
    args = parser.parse_args(argv)

    here = Path(__file__).resolve().parent.parent
    fetcher = Fetcher(here / args.mirror, offline=args.offline, workers=args.workers)

    root = crawl(fetcher, recon_only=args.recon)
    if args.recon:
        return 0

    outdir = here / args.outdir
    write_outputs(root, outdir, with_descriptions=not args.no_descriptions)

    n_sections, n_keywords, max_depth = walk_stats(root)
    print(f"section {n_sections} 个, keyword {n_keywords} 个, 最大深度 {max_depth}")
    print(f"下载 {fetcher.downloaded} 页, 缓存命中 {fetcher.cache_hits} 页, 失败 {len(fetcher.failed)} 页")
    for rel, err in list(fetcher.failed.items())[:20]:
        print(f"  FAIL {rel}: {err}", file=sys.stderr)
    print(f"输出: {outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
