# CP2K 输入参数层级（Input Reference 整理）

CP2K 官方 Input Reference（<https://manual.cp2k.org/trunk/CP2K_INPUT.html>）是一棵很大的树：
**section**（`&FORCE_EVAL`、`&DFT`、`&SCF`……）层层嵌套，每个 section 下面又挂着若干
**keyword**（`EPS_SCF`、`CUTOFF`……）。本仓库把这棵树整理成了可搜索、可对账的形式，
所有产物都放在本目录 [`cp2k_input_params/`](.) 下。

## 产物

| 文件 | 内容 | 适合什么时候看 |
|---|---|---|
| [`CP2K_INPUT_OUTLINE.txt`](CP2K_INPUT_OUTLINE.txt) | **只有 section 的骨架大纲**（127 KB），每段标出参数个数与子段个数 | 想一眼看清"谁包含谁" |
| [`CP2K_INPUT_REFERENCE.txt`](CP2K_INPUT_REFERENCE.txt) | **完整层级树**（6.5 MB）：section / keyword 的缩进嵌套 + 每个参数的类型、默认值、用法、说明；⭐ 为手册标注的常用参数 | 查某个参数属于哪个段、默认是什么 |
| [`CP2K_INPUT_CODE_BLOCK.txt`](CP2K_INPUT_CODE_BLOCK.txt) | 缩进式 `&SECTION … &END` 输入骨架（1.2 MB） | 想直接抄一份"全参数模板" |
| [`CP2K_INPUT_REFERENCE.json`](CP2K_INPUT_REFERENCE.json) | 同一棵树的机器可读版（15 MB） | 写工具、生成表单/schema/校验器 |

> 只是要写输入文件的话，另有两份更省事：
> [`USER_PARAMETERS.md`](USER_PARAMETERS.md)（及中文版
> [`USER_PARAMETERS_CHINESE.md`](USER_PARAMETERS_CHINESE.md)）是**决策面清单** ——
> 手册标 ⭐ 的 324 个参数按段列出，用来判断"这个段里该关心哪几个"；
> [`COMMON_SETTINGS.md`](COMMON_SETTINGS.md) 是**教程式速查**（10 类任务，
> 单点能 / SCF 详细控制 / 基础设置 / 离子与单胞弛豫 / AIMD / NEB / 输出控制 /
> 自旋磁矩 / Hubbard / 多重态），带默认值和最小可跑示例。

## 规模

以 CP2K trunk（2026.2 开发版）为准：

- **2953** 个页面、**2952** 个 section（另有 1 个顶层入口页）
- **27425** 个 keyword
- 最大嵌套深度 **15** 层

## 层级怎么读

`CP2K_INPUT_REFERENCE.txt` 里缩进即包含关系，例如：

```
&SCF
# Parameters needed to perform an SCF run.
    ⭐ EPS_SCF                          [real, default: 1.00000000E-005, usage: EPS_SCF 1.e-6]
        Target convergence threshold for the inner SCF cycle.
      MAX_SCF                           [integer, default: 50, ...]
```

- `&` 开头 = section（输入块）；下面的名字 = 该 section 的 keyword
- 每层子 section 缩进 +4；keyword 比所属 section 深 4 空格，其描述再深 4 空格
- `[类型, default: 默认值, usage: 用法]`，`⭐` 表示手册把它标成了常用/重要参数
  （`⭐` 占 2 列，与不带星时的两个空格等宽，所以名字列始终对齐）
- 在 CP2K 输入文件里的写法就是 `&SCF` … `/`（或 `&END SCF`），keyword 写在段内

## 重新生成

```bash
# 全量抓取 + 生成（HTML 会缓存在 _cp2k_mirror/，重跑不重复下载）
python tools/cp2k_ref_hierarchy.py

# 已经有缓存时：只重新渲染，完全不联网
python tools/cp2k_ref_hierarchy.py --offline

# 只想看规模统计，不写文件
python tools/cp2k_ref_hierarchy.py --recon

# 指定别的输出目录
python tools/cp2k_ref_hierarchy.py --outdir /tmp/cp2k-ref
```

> `_cp2k_mirror/` 只是可再生的下载缓存（已 gitignore，平时可删）。
> 一旦删掉，`--offline` 就没得读了，需要联网重跑一次抓取，约 4~5 分钟。

## 校验

```bash
python tools/verify_cp2k_reference.py
```

常用参数速查 [`COMMON_SETTINGS.md`](COMMON_SETTINGS.md) 与决策面清单
[`USER_PARAMETERS.md`](USER_PARAMETERS.md)（中文版
[`USER_PARAMETERS_CHINESE.md`](USER_PARAMETERS_CHINESE.md)）的默认值都取自同一棵树，
可以单独校验它们是否最新：

```bash
python tools/make_cheatsheet.py --check
python tools/make_user_params.py --check
python tools/make_user_params_zh.py --check
```

校验是独立于抓取过程实现的，会检查：

1. 镜像里每个页面都在树里（没有孤儿页），且每个页面的 keyword 序列与树完全一致；
2. 磁盘上的四份产物与"用当前代码重新渲染"的结果**逐字节一致**
   —— 这一条同时覆盖"产物是否过期"和"渲染是否稳定"；
3. 代码块文件里 `&SECTION` / `&END` 严格配对；
4. 没有三个字段全空的脏 keyword，也没有描述里混进页脚/版权行的情况。

## 实现要点（踩过的坑）

- **Subsections 链接是相对当前页目录的**，且写成 `<名字>/<子名字>.html`：
  `CP2K_INPUT/FORCE_EVAL/DFT/SCF.html` 里指向 OT 的链接是 `SCF/OT.html`，
  不是 `OT.html`，也不是站点根相对。层级以页面自带的 Subsections 区块为准，
  **不要**用全站侧边栏（那里混了 Methods/Technologies 等非 Input Reference 页面）。
- **keyword 区块不能用 `<div …>(.*?)</div>` 切**：permalink 是嵌套的 `div`，
  非贪婪匹配会在那里就收尾，导致 Type/Default/Usage 全丢。改用 `<h3 class="rubric">` 作锚点。
- **`Usage` 是这一段最后一项**，终止符是 `</p>` 而不是 `<br />`。
- **必须先砍掉页脚**（`<footer>` / `rst-footer-buttons`）：否则每页最后一个 keyword
  的描述会把 "Previous Next © Copyright …" 整段吞进去。描述尾部的
  `<small>[Edit on GitHub]</small>` 要整个元素删掉，只删标签会留下孤立的 `[`。
- **section 名字本身可能含点**（如 SMEAGOL 下的 `BS.SUBSYSTEMSBOUNDARIES`），
  所以 JSON 里显式存了 `parent_path`，不能靠 `rsplit(".")` 反推父级。

对应的回归测试在 [`tests/test_cp2k_ref_hierarchy.py`](../tests/test_cp2k_ref_hierarchy.py)，
全部离线运行（用手工构造的 HTML 片段和一个合成镜像做端到端爬取），
不联网也能跑：`python -m unittest tests.test_cp2k_ref_hierarchy`。
