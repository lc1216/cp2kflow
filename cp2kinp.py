"""🧩 CP2K 输入文件的结构化编辑引擎。

取代此前各工作流里的 `readlines()` + 状态机 + 正则手术 —— 那套写法已经出过
"势函数名写成 GTH-PBE-q16-q16"、"&MOTION 缺 &END 时下标越界"、
"缺少段时静默截断"等一系列问题。

设计约束
--------
1. **往返无损**：对未修改的输入，`parse()` → `dump()` 必须与原文本逐字节一致
   （注释、空行、缩进、末尾换行都保留），这样 diff 只体现真正的改动。
2. 段按名字配对 `&END`；找不到结束标记就抛 `InpParseError`，绝不静默截断。
3. 修改只做三件事：改关键字值、增删段、替换段体；其余内容原样保留。

用法::

    doc = cp2kinp.parse(open("geo_opt.inp").read())
    doc.set_path("GLOBAL/RUN_TYPE", "MD")
    doc.drop_path("FORCE_EVAL/DFT/KPOINTS")
    coord = doc.find("FORCE_EVAL/SUBSYS/COORD")
    coord.replace_body(["      Fe  0.0 0.0 0.0\\n"])
    motion = doc.ensure("MOTION")
    motion.drop_children(keep=("CONSTRAINT",))
    open("aimd.inp", "w").write(doc.dump())
"""

import copy
import re
from dataclasses import dataclass, field
from typing import Iterator, List, Optional, Sequence, Tuple, Union

_SECTION_RE = re.compile(r'^&([A-Za-z_][A-Za-z0-9_]*)')
_KEY_RE = re.compile(r'^(\s*)(\S+)(\s*)(.*)$')


class InpParseError(ValueError):
    """输入文件结构不合法（段嵌套/结束标记）。"""


def _indent_of(text):
    return text[:len(text) - len(text.lstrip())]


def _section_arg(header: str) -> str:
    """从 `  &KIND Fe` 里取出 `Fe`（行内参数，已去注释/去换行）。"""
    if not header:
        return ""
    text = header.split("#")[0].split("!")[0].strip()
    parts = text.split(None, 1)
    return parts[1].strip() if len(parts) > 1 else ""


@dataclass
class RawLine:
    """原样保留的一行（含换行符）。"""
    text: str

    def __post_init__(self):
        if not self.text.endswith("\n"):
            self.text = self.text + "\n"


@dataclass
class Section:
    """一个 &SECTION ... &END SECTION 块。"""
    name: str                      # 规范化大写；根节点为空串
    header: str = ""               # 原始 &SECTION 行（含缩进与行内参数）
    body: List[Union[RawLine, "Section"]] = field(default_factory=list)
    end_text: str = ""             # 原始 &END 行
    indent: str = ""               # header 的缩进

    # ---- 只读视图 ----
    @property
    def arg(self) -> str:
        """段行上的行内参数（`&KIND Fe` → 'Fe'；无参数则空串）。"""
        return _section_arg(self.header)

    @property
    def lines(self) -> List[RawLine]:
        """直接子级的原始文本行（不含子段）。"""
        return [item for item in self.body if isinstance(item, RawLine)]

    @property
    def sections(self) -> List["Section"]:
        """直接子段。"""
        return [item for item in self.body if isinstance(item, Section)]

    def text(self) -> str:
        out = []
        _dump_section(self, out)
        return "".join(out)

    def clone(self) -> "Section":
        """深拷贝本段（用于把母版的 &KIND 等原样搬到新输入文件里）。"""
        return copy.deepcopy(self)

    # ---- 关键字 ----
    def line_of(self, key) -> Optional[RawLine]:
        wanted = key.upper()
        for item in self.body:
            if isinstance(item, RawLine):
                token = item.text.strip().split(None, 1)
                if token and token[0].upper() == wanted:
                    return item
        return None

    def get(self, key, default=None):
        line = self.line_of(key)
        if line is None:
            return default
        parts = line.text.strip().split(None, 1)
        return parts[1].strip() if len(parts) > 1 else ""

    def set(self, key, value, comment=None):
        """设置关键字值：命中则原地替换（保留缩进与分隔宽度），否则追加到段末。"""
        line = self.line_of(key)
        text = str(value)
        if line is not None:
            m = _KEY_RE.match(line.text.rstrip("\n"))
            indent, token, sep, _old = m.group(1), m.group(2), m.group(3), m.group(4)
            tail = f"   # {comment}" if comment else ""
            line.text = f"{indent}{token}{sep or ' '}{text}{tail}\n"
            return line
        new = RawLine(f"{self.child_indent()}{key} {text}\n")
        self._append_raw(new)
        return new

    def drop(self, key) -> int:
        """删除所有匹配的关键字行，返回删除条数。"""
        wanted = key.upper()
        keep, removed = [], 0
        for item in self.body:
            if isinstance(item, RawLine):
                token = item.text.strip().split(None, 1)
                if token and token[0].upper() == wanted:
                    removed += 1
                    continue
            keep.append(item)
        self.body = keep
        return removed

    def child_indent(self, step="  "):
        return (self.indent or "") + step

    # ---- 段操作 ----
    def first(self, name) -> Optional["Section"]:
        wanted = name.upper()
        for sec in self.sections:
            if sec.name == wanted:
                return sec
        return None

    def all(self, name) -> List["Section"]:
        wanted = name.upper()
        return [sec for sec in self.sections if sec.name == wanted]

    def ensure(self, name, args="", lines=None):
        """取子段，不存在则创建（段级 ensure，供逐层改写使用）。"""
        child = self.first(name)
        if child is None:
            child = self.append_section(name, args, lines)
        return child

    def append_section(self, name, args="", lines: Optional[Sequence[str]] = None):
        """在段末追加一个子段（&NAME args / lines / &END NAME）。"""
        name = name.upper()
        indent = self.child_indent()
        header = f"{indent}&{name}{(' ' + args) if args else ''}\n"
        sec = Section(name=name, header=header, body=[], end_text=f"{indent}&END {name}\n",
                      indent=indent)
        for line in (lines or []):
            sec.body.append(RawLine(line if line.endswith("\n") else line + "\n"))
        self.body.append(sec)
        return sec

    def insert_section(self, index, name, args="", lines=None):
        sec = self.append_section(name, args, lines)
        self.body.remove(sec)
        self.body.insert(index, sec)
        return sec

    def replace_body(self, lines: Sequence[str], keep_sections: bool = False):
        """用给定行替换段的直接文本行（子段默认一并清掉）。"""
        kept = [item for item in self.body if isinstance(item, Section)] if keep_sections else []
        self.body = kept + [RawLine(l if l.endswith("\n") else l + "\n") for l in lines]

    def drop_children(self, keep: Sequence[str] = ()) -> List[str]:
        """删除子段（keep 中的名字保留），返回被删段名列表。"""
        keep_upper = {k.upper() for k in keep}
        removed = []
        keep_body = []
        for item in self.body:
            if isinstance(item, Section) and item.name not in keep_upper:
                removed.append(item.name)
                continue
            keep_body.append(item)
        self.body = keep_body
        return removed

    def rename(self, new_name):
        """改名（同时改写 &END 行），保留缩进与行内参数。"""
        new_name = new_name.upper()
        old = self.name
        self.name = new_name
        if self.header:
            rest = self.header.lstrip()
            indent = self.header[:len(self.header) - len(rest)]
            rest = re.sub(r'^&[A-Za-z_][A-Za-z0-9_]*', f'&{new_name}', rest, count=1)
            self.header = indent + rest
        if self.end_text:
            text = self.end_text.rstrip("\n")
            if re.search(r'&END\s+\S+', text, flags=re.IGNORECASE):
                text = re.sub(r'(&END\s+)\S+', rf'\g<1>{new_name}', text, flags=re.IGNORECASE)
            else:
                text = f"{text} {new_name}"
            self.end_text = text + "\n"
        return old

    def _append_raw(self, raw: RawLine):
        """把新行插到最后一个直接文本行之后（保住其后子段的位置）。"""
        for i in range(len(self.body) - 1, -1, -1):
            if isinstance(self.body[i], RawLine):
                self.body.insert(i + 1, raw)
                return
        self.body.append(raw)


def _dump_section(sec: Section, out: List[str]):
    if sec.header:
        out.append(sec.header if sec.header.endswith("\n") else sec.header + "\n")
    for item in sec.body:
        if isinstance(item, Section):
            _dump_section(item, out)
        else:
            out.append(item.text if item.text.endswith("\n") else item.text + "\n")
    if sec.end_text:
        out.append(sec.end_text if sec.end_text.endswith("\n") else sec.end_text + "\n")


class InpDoc:
    """一份 CP2K 输入文件。"""

    def __init__(self, root: Section, trailing_newline=True):
        self.root = root
        self.trailing_newline = trailing_newline

    # ---- 解析 / 输出 ----
    @classmethod
    def parse(cls, source) -> "InpDoc":
        if isinstance(source, str):
            text = source
            lines = text.splitlines(keepends=True)
            trailing = text.endswith("\n")
        else:
            lines = list(source)
            text = "".join(lines)
            trailing = text.endswith("\n")

        root = Section(name="", header="", body=[], end_text="", indent="")
        stack = [root]
        for raw in lines:
            stripped = raw.strip()
            upper = stripped.upper()
            if upper.startswith("&END"):
                if len(stack) == 1:
                    raise InpParseError(f"出现多余的 &END（没有对应的段开始）: {raw!r}")
                stack.pop().end_text = raw
                continue
            match = _SECTION_RE.match(stripped)
            if match:
                name = match.group(1).upper()
                sec = Section(name=name, header=raw, body=[], end_text="", indent=_indent_of(raw))
                stack[-1].body.append(sec)
                stack.append(sec)
                continue
            stack[-1].body.append(RawLine(raw))

        if len(stack) != 1:
            top = stack[-1]
            raise InpParseError(
                f"段 &{top.name} 缺少 &END {top.name} 结束标记"
                f"（从 {top.header.strip()!r} 开始）")
        return cls(root, trailing_newline=trailing)

    def dump(self) -> str:
        out: List[str] = []
        _dump_section(self.root, out)
        text = "".join(out)
        if not self.trailing_newline and text.endswith("\n"):
            text = text[:-1]
        return text

    # ---- 路径查找 ----
    def find(self, path: str) -> Optional[Section]:
        """按 "MOTION/CELL_OPT" 形式的路径取第一个匹配的段。"""
        node = self.root
        for part in [p for p in path.split("/") if p]:
            node = node.first(part)
            if node is None:
                return None
        return node

    def find_all(self, path: str) -> List[Section]:
        """返回路径末尾名字下的**全部**匹配段（如 BAND 下的所有 &REPLICA）。"""
        parts = [p for p in path.split("/") if p]
        if not parts:
            return []
        node = self.root
        for part in parts[:-1]:
            node = node.first(part)
            if node is None:
                return []
        return node.all(parts[-1])

    def require(self, path: str) -> Section:
        sec = self.find(path)
        if sec is None:
            raise InpParseError(f"输入文件缺少段: &{path}")
        return sec

    # ---- 路径改写 ----
    def set_path(self, path: str, value, comment=None):
        parent_path, _, key = path.rpartition("/")
        sec = self.require(parent_path) if parent_path else self.root
        return sec.set(key, value, comment=comment)

    def ensure(self, path: str) -> Section:
        """按路径取段，不存在则逐级创建。"""
        node = self.root
        for part in [p for p in path.split("/") if p]:
            node = node.ensure(part)
        return node

    def drop_path(self, path: str) -> int:
        """删除路径末尾的段（含子段），返回删除条数。"""
        parent_path, _, name = path.rpartition("/")
        parent = self.require(parent_path) if parent_path else self.root
        before = len(parent.body)
        parent.body = [item for item in parent.body
                       if not (isinstance(item, Section) and item.name == name.upper())]
        return before - len(parent.body)

    def drop_sections(self, name, path=None) -> int:
        """删除（指定路径下或全树中）所有同名段，返回删除个数。"""
        root = self.require(path) if path else self.root
        wanted = name.upper()
        removed = 0

        def walk(node):
            nonlocal removed
            kept = []
            for item in node.body:
                if isinstance(item, Section):
                    if item.name == wanted:
                        removed += 1
                        continue
                    walk(item)
                kept.append(item)
            node.body = kept

        walk(root)
        return removed

    def find_deep(self, name) -> Optional[Section]:
        """全树范围内找第一个同名段（不限定层级，如任意位置的 &MGRID）。"""
        for sec in self.iter_sections(name):
            return sec
        return None

    def rename_path(self, path: str, new_name: str):
        return self.require(path).rename(new_name)

    def iter_sections(self, name: Optional[str] = None) -> Iterator[Section]:
        wanted = name.upper() if name else None

        def walk(node):
            for sec in node.sections:
                if wanted is None or sec.name == wanted:
                    yield sec
                yield from walk(sec)

        return walk(self.root)


def parse(source) -> InpDoc:
    """便捷函数：接受 str 或行列表。"""
    return InpDoc.parse(source)


def load(path) -> InpDoc:
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return InpDoc.parse(fh.read())


def save(doc: InpDoc, path, newline="\n"):
    with open(path, "w", encoding="utf-8", newline=newline) as fh:
        fh.write(doc.dump())
