# 文档索引

| 文件 | 内容 | 什么时候看 |
|---|---|---|
| [`architecture.md`](architecture.md) | 目录结构与模块职责、新增工作流该动哪些文件 | 改动代码前 |
| [`cli.md`](cli.md) | 命令总览与常用开关 | 想知道某个命令能干什么 |
| [`cli-help.txt`](cli-help.txt) | 帮助菜单的**原始输出快照**（由 `python cp2kflow.py help` 生成） | 想在编辑器里搜命令 |
| [`testing.md`](testing.md) | 测试怎么跑、每个测试文件覆盖什么、**CP2K 关键字事实备忘** | 改 CP2K 输入生成逻辑前**必看** |

## 关于"CP2K 关键字事实备忘"

`testing.md` 里那一节记录了逐条核对过的 CP2K 手册/官方回归测试结论
（`&VELOCITY` 归属、`&RI_RPA .TRUE.` 开关语义、`&BAROSTAT` 无 `TYPE`、
`&CI_NEB` 段存在即启用、`&PRINT/&PDOS` 的版本差异……）。
本仓库的原则是：**改 CP2K 输入生成逻辑前先查证据，不凭印象加关键字**——
这些结论就是为此积累的，避免重复踩坑。
