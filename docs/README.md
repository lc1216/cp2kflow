# 文档索引

| 文件 | 内容 | 什么时候看 |
|---|---|---|
| [`architecture.md`](architecture.md) | 目录结构与模块职责、新增工作流该动哪些文件 | 改动代码前 |
| [`commands.md`](commands.md) | **命令参考手册（执行向导的完整版）**：每条命令的执行目录、前置条件、参数与开关、产物、常见坑、相关测试 | 要跑某条命令 / 改命令行为前 |
| [`cli.md`](cli.md) | 命令总览与常用开关（简表，细节一律指向 `commands.md`） | 想快速扫一眼有哪些命令 |
| [`cli-help.txt`](cli-help.txt) | 帮助菜单的**原始输出快照**（由 `python cp2kflow.py help` 生成；只有执行向导，细节看 `commands.md`） | 想在编辑器里搜命令 |
| [`testing.md`](testing.md) | 测试怎么跑、每个测试文件覆盖什么、**CP2K 关键字事实备忘** | 改 CP2K 输入生成逻辑前**必看** |
| [`../cp2k_input_params/cp2k-input-reference.md`](../cp2k_input_params/cp2k-input-reference.md) | **CP2K 全部输入参数的层级结构**（2952 个 section / 27425 个 keyword）及其生成与校验方式 | 查某个参数属于哪个段、默认值是什么 |
| [`../cp2k_input_params/USER_PARAMETERS.md`](../cp2k_input_params/USER_PARAMETERS.md) | **用户决策面清单**：全树 2.7 万参数里，手册只用粗体标出 **386 处 / 324 个名字**（1.4%），本文件按段列出这份清单 + 关键入口子段（说明为手册英文原文） | 判断"这个段里我该关心哪几个" |
| [`../cp2k_input_params/USER_PARAMETERS_CHINESE.md`](../cp2k_input_params/USER_PARAMETERS_CHINESE.md) | 上面那份的**中文版**，条目完全相同、说明换成中文 | 同上，但想读中文 |
| [`../cp2k_input_params/COMMON_SETTINGS.md`](../cp2k_input_params/COMMON_SETTINGS.md) | **常用参数速查**（10 个主题）：单点能 · SCF 详细控制 · 基础设置 · 离子/单胞弛豫 · AIMD · NEB · 输出控制 · 自旋磁矩 · Hubbard · 多重态，含默认值与最小可跑示例 | 动手写输入文件时 |
| [`../cp2k_input_params/CP2K_INPUT_OUTLINE.txt`](../cp2k_input_params/CP2K_INPUT_OUTLINE.txt) | 上面那份的**骨架大纲**：只有 section 的包含关系 | 想一眼看清层级 |
| [`../cp2k_input_params/CP2K_INPUT_REFERENCE.txt`](../cp2k_input_params/CP2K_INPUT_REFERENCE.txt) | 完整层级树（含每个参数的类型/默认值/用法/说明） | 查参数细节 |
| [`../cp2k_input_params/CP2K_INPUT_REFERENCE.json`](../cp2k_input_params/CP2K_INPUT_REFERENCE.json) | 同一棵树的机器可读版 | 写工具/schema |

## 关于"CP2K 关键字事实备忘"

`testing.md` 里那一节记录了逐条核对过的 CP2K 手册/官方回归测试结论
（`&VELOCITY` 归属、`&RI_RPA .TRUE.` 开关语义、`&BAROSTAT` 无 `TYPE`、
`&CI_NEB` 段存在即启用、`&PRINT/&PDOS` 的版本差异……）。
本仓库的原则是：**改 CP2K 输入生成逻辑前先查证据，不凭印象加关键字**——
这些结论就是为此积累的，避免重复踩坑。

要查"某个关键字到底属于哪个 section、默认值是多少"这类问题时，
先看 [`cp2k_input_params/cp2k-input-reference.md`](../cp2k_input_params/cp2k-input-reference.md)
整理的全量层级（由手册自动抓取并校验，比凭记忆可靠）。
