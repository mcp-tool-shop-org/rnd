<p align="center">
  <a href="README.ja.md">日本語</a> | <a href="README.md">English</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.hi.md">हिन्दी</a> | <a href="README.it.md">Italiano</a> | <a href="README.pt-BR.md">Português (BR)</a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/brand/main/logos/rnd/readme.png" alt="Research and Development" width="400">
</p>

<p align="center">
  <a href="https://github.com/mcp-tool-shop-org/rnd/actions/workflows/ci.yml"><img src="https://github.com/mcp-tool-shop-org/rnd/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://codecov.io/gh/mcp-tool-shop-org/rnd"><img src="https://codecov.io/gh/mcp-tool-shop-org/rnd/branch/main/graph/badge.svg" alt="Coverage"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License"></a>
  <a href="https://mcp-tool-shop-org.github.io/rnd/"><img src="https://img.shields.io/badge/Landing_Page-live-blue" alt="Landing Page"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/mcp-tool-shop-org/rnd"><img src="https://api.scorecard.dev/projects/github.com/mcp-tool-shop-org/rnd/badge" alt="OpenSSF Scorecard"></a>
  <a href="https://www.bestpractices.dev/projects/17761"><img src="https://www.bestpractices.dev/projects/17761/badge" alt="OpenSSF Best Practices"></a>
</p>

工作室的研究平台。来自任何领域的研究成果会以简短的 Markdown 条目形式快速呈现，每个来源都会被标记，并且每个结论都会被标记为已验证或未验证。实验与它们所测试的条目并列。外部目录会被镜像和评估，并且一个注册表会列出工作室可以使用的研究工具。一个命令可以搜索所有内容。

## 它所处的位置：位于 readouts 之前

两个存储空间保存着工作室的知识，并且它们执行不同的任务。

| | 研发（此仓库） | [readouts](https://github.com/mcp-tool-shop-org/readouts) |
|---|---|---|
| 角色 | 研究平台：接收、实验、开放性问题 | 知识库：经过验证的知识库 |
| 速度 | 几分钟内完成一个条目，结论从 `unverified` 开始 | 由研究团队构建和验证 |
| 形式 | Markdown 条目，每个条目一个主题 | 每个领域一个 SQLite 知识库 |
| 混乱程度 | 有目的地混乱：有争议的结论、死胡同和临时结果会一直显示 | 完全不混乱：每一行都有来源并经过验证 |

知识的流动方向：

1. **研究平台。** 一个研究成果以条目的形式呈现在这里。它的结论从 `[unverified]` 开始，并且只有在记录了验证它的内容时，才会标记为 `[verified]`。
在我们的机器上进行的测量结果会以 `rig` 来源的形式呈现，其配置位于 `experiments/` 中。
2. **内部知识库。** 一旦某个主题的关键结论得到证实，它就会被构建到 readouts 的私有工作仓库中的知识库中，或者添加到现有的知识库中。**推广是完成实验的一部分**（主管，2026-10-09）。当实验结果提交到这里时，它的 readouts-internal 更新将在同一会话或下一个会话中进行，并附带图表。没有任何内容会在研究平台上停留超过一周。定期的少量更新胜过一次大型更新。实验的 README 文件会记录其推广情况，并在其结果下方添加一行：“已推广：readouts-internal `<kb>` 波次 `<n>`，`<date>`”，或者说明为什么尚未推广。
3. **公共知识库。** 当知识库被添加到导出允许列表中时，它将被发布到公共 readouts 仓库。

从这里开始，`rnd readouts`会搜索每一个readouts知识库，这样一来，只需一个座位就能同时到达两家商店。首先搜索长椅，然后搜索架子，最后研究缝隙。

这里的研究不仅限于工作室自己的领域。每个条目都会分别记录两件事：知识是什么，以及它对工作室意味着什么（`relevance: act | watch | reference`）。`reference` 是一个明确的结论。

## 使用方法

需要 Python 3.10 或更高版本，并且不需要其他任何东西（仅使用标准库）。可以在 Windows、macOS 和 Linux 上运行。从仓库的根目录：

```bash
python -m rnd --self-check                  # read-only environment, SQLite/FTS5, git & index diagnostic (--json)
python -m rnd search cuda graphs            # full-text over entries + catalogues (--since/--until/--tag/--relevance)
python -m rnd search --exact PAIR           # whole words, same case: the product, not the word
python -m rnd probe https://github.com/NVIDIA/NeMo-Relay   # licence, release, telemetry hits, already in rnd?
python -m rnd show 2026-10-07-cuda-graphs   # one entry, with backlinks
python -m rnd list --relevance act --since 2026-11-01 --limit 20  # what needs doing
python -m rnd tools                         # instruments this seat can use
python -m rnd readouts splice glitch --any  # search the readouts knowledge bases too (--show <kb>:<slug>)
python -m rnd catalog lanes                 # NVIDIA skills by lane, with studio fit
python -m rnd catalog list --fit adjacent   # skills worth using when the need arises
python -m rnd new "Paper title" --kind paper --field audio --tag pitch
python -m rnd new-question "Why does X happen?" --field audio
python -m rnd sync --check                  # verify numbers bound to experiments/<id>/results.json
python -m rnd check                         # validate every file (--json, --errors-only; exit 1 on errors)
python -m rnd similar 2026-10-07-cuda-graphs --limit 3  # closest claims in other entries (or --text "…")
python -m rnd digest --since v1.1.24.0.14   # entries, claims and questions changed (--until, --field, --kind)
python -m rnd sql "SELECT tier, count(*) FROM sources GROUP BY tier"
python -m rnd change "what changed"         # add a changelog fragment under changes/ (nano by default)
python -m rnd bump --note "release note"    # release PR: apply changes/ fragments, bump version + CHANGELOG
```

每个列表命令都支持供代理（agent）使用的 `--json` 参数。`rnd.cmd`（Windows）和 `rnd.sh`（POSIX shell）是简单的包装器，因此该命令可以从任何目录运行。

要从其他项目中使用该工具，请从 PyPI 安装它：

```bash
pip install mcptoolshop-rnd
```

这将安装 `rnd` 命令，而不是库：条目存储在这个仓库中。该命令会按照以下顺序查找库：`--library DIR`，然后 `$RND_ROOT`，然后是当前目录或其上方目录中包含 `entries/` 和 `instruments/` 的最近文件夹。在库外部，它会以 `NO_LIBRARY` 停止；只有 `rnd --self-check`、`rnd readouts`、`rnd abmine` 和 `rnd raw`（当 `--public` 或 `$RND_DATA` 设置时）才能在没有库的情况下工作。

在 Python 中，导入 `mcptoolshop_rnd`：这个名称始终有效。`rnd` 作为兼容性别名保留，但一个不相关的 PyPI 包也称为 `rnd`，如果两者都已安装，它可能会取代该别名。`rnd` 命令和 `python -m mcptoolshop_rnd` 无论如何都会继续工作。

该库每天都会发生变化，因此版本有五个部分，格式为 `MAJOR.MINOR.PATCH.MICRO.NANO`。前三段用于标识 `rnd` 工具的版本；MICRO 表示库的结构性更改，而 NANO 表示普通更新。普通更新会在 `changes/` 下添加一个变更日志片段，通过 `rnd change`；在发布时，`rnd bump` 会使用所有片段，通过最高的片段级别将版本提升一次，并编写一个 CHANGELOG 部分。

退出代码：`0` 正常 · `1` 无效的库文件 · `2` 用法错误或未找到 · `3` 运行时失败（外部工具或意外错误）。错误会打印一个代码、一条消息和一个提示；`--debug` 会添加回溯信息。

## 布局

| 路径 | 内容 | 谁编辑 |
|------|------|-----------|
| `entries/YYYY/*.md` | 研究条目：事实的来源 | 人和代理 |
| `questions/*.md` | 开放的和已解决的研究问题 | 人和代理 |
| `changes/*.md` | 未发布的变更日志片段（`rnd change`） | 人和代理（`rnd bump` 消耗） |
| `experiments/<name>/` | 配置、固定输入、`results.json` 和结果收据 | 人和代理 |
| `experiments/<name>/collect.json` | 从工具仓库中收集的记录，记录在固定的提交点（`rnd collect`） | 人 |
| `instruments/*.md` | 研究平台可以使用的工作室工具和协议（`kind: instrument`） | 仅供研发席位使用（已审核的差异） |
| `licences/registry.json` | 经过来源审核的模型、数据集和依赖项许可证（由 `licences/snapshot.py` 检查） | 研发席位（已审核的差异） |
| `catalogs/<name>/source.json` | 目录的来源 | 人 |
| `catalogs/<name>/catalog.json` | 从 `rnd catalog sync` 获得的固定快照 | 生成；绝不手动编辑 |
| `catalogs/<name>/review.json` | 工作室的适用性和每个系列和项目的说明 | 人 |
| `datapacks/<name>/spec.json` | 数据包包含的内容：包括 glob 模式、许可证、生成器、主机 | 人 |
| `datapacks/<name>/datapack.json` | 来自 `rnd datapack build` 的清单：每个文件的 SHA-256、许可证、固定版本 | 生成；绝不手动编辑 |
| `datapacks/<name>/hosted.json` | 上传的位置（仓库修订版） | 上传后 |
| `mcptoolshop_rnd/` | 命令行界面 | 代码 |
| `rnd/` | `mcptoolshop_rnd` 的兼容性别名 | 代码 |
| `rnd.db` | SQLite FTS5 索引，当文件发生更改时自动重建 | 生成；不在 git 中 |
| `rnd.misses.jsonl` | 位于 `rnd.db` 旁边的本地零命中搜索日志（`RND_NO_USAGE=1` 禁用） | 生成；不在 git 中 |

## 条目格式

```markdown
---
id: 2026-10-07-cuda-graphs        # defaults to the file name
title: CUDA Graphs
date: 2026-10-07
kind: concept                     # finding concept release paper tool catalog rig-fact event question decision instrument
relevance: reference              # act | watch | reference
fields: [gpu-computing]           # any research field, open vocabulary
tags: [cuda-graphs, pytorch]
---

## Summary
## Key points
## Studio relevance
## Claims
- [unverified] A checkable statement.
- [verified] [c-a1b2c3d4] A checked statement. (via: what checked it, date)
## Sources
- [primary] https://… — publisher
```

- **来源层级：** `primary`（供应商文档、论文、仓库）、`secondary`（信誉良好的文章）、`aggregator`（摘要网站、AI 搜索输出）、`user`（由人提供：幻灯片、笔记）、`rig`（在我们的机器上测量）。
- **声明置信度：** `unverified`、`verified`、`disputed`、`wrong`、`superseded`。`verified` 或 `wrong` 声明必须通过 `(via: …)` 注明是什么验证了该声明。
- `[[entry-id]]` 链接条目；`rnd show` 列出反向链接。

## 变更日志片段

更新不会直接编辑 `mcptoolshop_rnd/__init__.py` 或 `CHANGELOG.md`，因此并行分支永远不会在版本行上发生冲突：

```bash
python -m rnd change "Add study of XYZ"                # writes changes/YYYY-MM-DD-<hex>-<slug>.md (level: nano)
python -m rnd change "New tool feature" --level minor  # levels: nano | micro | patch | minor | major
python -m rnd bump --dry-run                           # preview version bump from changes/ fragments
python -m rnd bump                                     # release PR: bump once, update CHANGELOG.md, delete fragments
```

如果没有 `changes/` 下的文件，`rnd bump [nano|micro|…] [--note …]` 将保持其 git-diff 行为。`__init__.py` 和 `CHANGELOG.md` 都通过临时文件进行暂存，并与 `os.replace` 交换，如果 CHANGELOG 交换失败，则回滚 `__init__.py`。如果崩溃导致 `__init__.py` 领先于 `CHANGELOG.md`，则重新运行该操作，匹配级别将完成更新，并且任何其他级别都会拒绝，并显示 `BAD_CHANGELOG`。如果崩溃导致在交换这两个文件后，在 `changes/` 下存在片段，则重新运行 `rnd bump`，它会看到顶部 `CHANGELOG.md` 部分已经与 `__version__` 匹配，并且包含每个片段的要点，然后删除剩余的片段，而不会创建第二个更新。`rnd check` 会将任何格式错误的片段报告为错误。

## 限定数字

一个实验可以将公共安全摘要编号保存在 `experiments/<id>/results.json` 中，并在条目、摘要或实验注释中直接绑定编号，位于文字之后：

```markdown
The judge scored 84.2%<!-- rnd:experiments/e4b/results.json#accuracy:.1% --> on the held-out split.
```

- 原始 Markdown、`grep` 和 SQLite 索引保留纯文本（`84.2%`）；
GitHub 和 Starlight 以没有可见标记或链接的方式呈现 `84.2%`。
- `rnd sync [paths…]` 使用 Python 格式规范重写来自 `results.json` 的已绑定文字；如果任何文字不同，`rnd sync --check` 将退出 `1`，且不进行写入。
- `rnd check` 将任何不同步的已绑定文字、缺失的文件或缺失的键视为错误，并在 `[verified]` 上发出警告，该警告指出，当某个声明的 `(via: …)` 名称为仓库实验时，仍然保留未绑定的编号——忽略纯整数（没有小数、百分号、千位分隔符或尾随单位），这些整数与条目标题或标签中的前一个单词配对，或者位于 `RTX` 或 `GTX`（3-4 位数字）、`CUDA` 或 `PTX`（1-2 位数字），或者 `Gemma`、`Llama`、`Qwen`、`Claude`、`GPT` 或 `Phi`（1 位数字）之后。

## 声明 ID 和链接

声明可以携带稳定的确定性 `c-<hex>` ID，并通过 ID 与较早的声明建立明确的关系（`supersedes`、`contradicts`、`supports`）：

```bash
python -m rnd claims                               # list indexed claims (--state, --entry, --field, --unlinked, --since/--until, --limit, --json)
python -m rnd claims assign <entry>                # add deterministic c-<hex> ids to one entry's claims
python -m rnd similar <entry> [--limit 5]          # closest claims in other entries (or --text "…", --claim, --state, --field)
python -m rnd reconcile <entry>                    # mark older claims (superseded / disputed / supported-by)
```

`rnd similar [<entry> | --text "…"]` 执行一个只读的 SQLite FTS5 BM25 查询，
针对 `claims_fts` 中的每个 `<entry>` 声明（或者一个 `--claim`，或者通过 `--text` 传递的候选句子，在存在条目文件之前），与其他条目进行比较（`--limit` 默认值为 5，可以通过重复的 `--state` 和 `--field` 进行筛选）。
它会标记 `superseded` 或 `disputed` 匹配项，并显示替换或否定它们的条目，
打印确切的 `(supersedes: id)` / `(contradicts: id)` / `(supports: id)` 子句和 `rnd reconcile <entry>` 命令，并且绝不会写入 `rnd.db` 或任何条目。
`rnd reconcile <entry>` 仅将 ID（如果缺失）、更新后的状态和反向关系（`superseded-by`、`contradicted-by`、`supported-by`）写入到旧声明的行中，位于其自身的文件中，而不触及其句子或任何其他行（留下一个被否定的 `[wrong]` 声明 `[wrong]`）。
`rnd claims assign` 和 `rnd reconcile` 都会拒绝（`MULTIPLE_CLAIMS_HEADINGS`），如果一个条目包含多于一个实际的 `## Claims` 标题，则不会写入。
`rnd check` 会在目标 ID 损坏、单向链接（提示运行 `rnd reconcile`，或者删除该子句并重置 `superseded` 或 `disputed` 状态）或未关闭的代码块时报错，
并且会在没有 `(superseded-by: …)` 链接的 `[superseded]` 声明时发出警告。
`rnd search` 和 `rnd show` 会标记 `superseded` 和 `disputed` 声明，并命名替换或否定它们的声明。

## 已更改的内容（摘要）

`rnd digest --since <git ref or YYYY-MM-DD> [--until <git ref or YYYY-MM-DD>] [--field …] [--kind …] [--json]` 将早期提交（从内存中的 git 对象解析，不触及工作树、git 索引、`rnd.db` 或临时文件）的库与当前树或可选的 `--until` 提交进行比较：

```bash
python -m rnd digest --since v1.1.24.0.14
python -m rnd digest --since 2026-11-19 --until 2026-12-03 --field gpu-computing --json
```

它会报告添加的条目、添加的声明、删除的声明、声明状态更改（`old_state -> new_state` 以及替换或反驳它们的项），以及打开、回答（带有回答声明 ID）和搁置的问题，以及计数。 `YYYY-MM-DD` 日期会解析为当前分支（`HEAD`）的第一个父系行中，提交者日期在该日期或之前，最新的提交。当双方都有 `id` 时，声明通过 `id` 匹配，否则通过 `(entry, exact text)` 匹配；因此，没有 ID 的声明在改写后会显示为删除一条声明并新增一条声明，绝不会显示为状态更改。

## 待解决的问题

待解决的问题以单独的 Markdown 文件形式存储在 `questions/` 下，状态为 `open`、`investigating`、`answered` 或 `parked`：

```bash
python -m rnd new-question "Does X hold on Y?" --field systems
python -m rnd questions --status open --tag cuda --since 2026-11-01 --limit 20 --json
```

当问题的 `status` 为 `answered` 时，其前置元数据（frontmatter）中的 `answered_by` 列表必须包含至少一个现有的声明 ID；`rnd check` 会将没有现有声明 ID 的 `answered` 问题视为错误。问题在 `rnd.db` 中被索引，并由 `rnd search` 和 `rnd show` 返回。

## 本地搜索失败日志

当 `rnd search` 没有返回任何匹配项时，它会将一行 JSON 数据（`time` 和 `query`）附加到本地 `.misses.jsonl` 文件中，该文件位于 `rnd.db` 旁边（`rnd.misses.jsonl` 位于仓库根目录中，git 忽略；或者 `<stem>.misses.jsonl` 位于 `--db` / `RND_DB` 旁边，因此 `--db foo.db` 会在其旁边写入 `foo.misses.jsonl`，而不是 `foo.db.misses.jsonl`）。 不会记录其他任何内容，也不会通过网络发送任何内容，`RND_NO_USAGE=1` 会关闭日志记录，并且删除该文件会完全删除它。 `rnd stats --usage` 会打印总的未命中计数以及最频繁的未命中查询。

## 工具文件和可选附加组件

- **工具文件（`instruments/*.md`）：** 仅由研发人员在经过审核的差异中进行编辑，该差异的描述列出了每个已更改的工具文件，绝不会由汇总外部内容的步骤或命令进行编辑（`rnd watch`、`rnd probe`、`rnd collect`、`rnd catalog sync`）。
- **核心依赖项和附加组件：** `rnd` 的核心仅保留 Python 标准库。 任何可选附加组件都位于可选组中，并且是延迟导入的；如果需要缺失的附加组件，则命令将失败，并显示 `MISSING_EXTRA` 和安装提示。

## 数据包

对于克隆来说太大或太多的已处理数据，以 **数据包** 的形式提供：字节存储在 Hugging Face 数据集仓库（在发布之前是私有的）上，库仅保留一个小型清单。 完整性模型来自 [research-packs](https://github.com/mcp-tool-shop-org/research-packs)：一个清单、每个文件一个 SHA-256、一个单命令验证和一个列表。

```bash
rnd datapack build natural-errors --source experiments/natural-errors  # reads datapacks/natural-errors/spec.json
rnd datapack list
hf download mcp-tool-shop/rnd-natural-errors --repo-type dataset --local-dir ne
rnd datapack verify natural-errors --copy ne/files                      # PASS when every byte matches
```

- **每个文件都需要许可证**，如规范中所述。 模型输出携带其模型的条款（例如，对于 Llama 3.1 输出，“基于 Llama 构建”）。 `rnd datapack build` 拒绝包含未覆盖文件的包。
- **每个生成模型都已固定**（Ollama 摘要、HF 版本或 API 模型 ID），并附带其角色。
- **`rnd check` 验证每个清单**，并在手动编辑的清单时报错。
- 上传时会携带 `datapack.json`，因此任何人都可以无需此仓库进行验证：`pip install mcptoolshop-rnd`。

## 收集的实验记录

一个工具仓库提交其自身的预注册规范和运行记录（interlock 的收据），就像每个仓库提交其 Atlas 地图一样。 库仅发布经过修剪的数字副本，由 `rnd collect` 从工具仓库中的固定提交中生成：

```bash
rnd collect                 # list the experiments that collect records
rnd collect e4b             # read each source with git show, trim it, write experiments/e4b/results/
rnd collect e4b --check     # recompute every output; exit 1 if any differs from the committed file
```

- **`experiments/<name>/collect.json`** 指的是仓库，以及从中读取数据的克隆仓库（`--clone` 可以覆盖）。它还包括每个源：其路径、提交记录、字节的 SHA-256 值、输出以及实验中的 `extract.py` 中的修剪函数。
- **固定的源永远不会更改。** 如果字节不再与固定的值匹配，则会拒绝该字节。
- **每个记录都包含来源信息：** 仓库、源路径以及修剪后的字节的 SHA-256 值。
- **在写入之前，每个输出都必须是安全的。** 不会保留任何机器路径、主目录或环境变量。实验的模块可以添加更严格的保护措施。一旦发生任何拒绝，将不会写入任何内容。

## 在试验之前测试工具

`rnd probe <url> …` 从每个来源的 API（而不是网页摘要）中回答有关工具或模型的第一组问题：

- **GitHub**（通过 `gh api`，因此它使用您的 GitHub CLI 登录）：许可证、是否已存档、上次推送、最新版本以及代码中是否存在“遥测”的搜索。 匹配项是需要阅读的线索，而不是确凿的证据；没有匹配项也不是证据。
- **Hugging Face：** 许可证标签，或者对于“其他”，卡片的许可证名称和链接；门禁；上次更改。
- **PyPI 和 npm：** 许可证、最新版本以及发布时间。
- **rnd 本身：** 对名称进行精确的单词搜索，以便您知道库是否已包含该名称。

无法访问的来源将被报告为未知，并附带原因。

## 监控来源

`rnd watch` 检查 [docs/watchlist.json](docs/watchlist.json) 中的来源，并报告自上次检查以来发生的新情况：

- NVIDIA 的技术博客；
- CUDA 工具包版本；
- NVIDIA 的新 Hugging Face 模型；
- NVIDIA 技能目录；
- 工作室运行的引擎和工具的发布版本，例如 Ollama、OpenVINO、PyTorch、ComfyUI 和 Claude Code。

```bash
python -m rnd watch                  # what's new; records what it saw
python -m rnd watch --no-save --json # look without recording
python -m rnd watch --since 2026-12-01 --no-save  # stateless date window, even on first run
python -m rnd watch --only ollama    # one source
```

它所看到的内容将保存在仓库外部的状态文件中（`--state`，否则 `$RND_WATCH_STATE`，否则 `Path.home() / ".rnd" / "watch-state.json"`，`~/.rnd/watch-state.json`），除非传递了 `--no-save`。
源的首次检查是基准：它会记录当前的项目，并且不报告任何新项目。预发布版本绝不会作为源的最新版本报告；如果有更新的预发布版本，会在最新版本旁边一并显示。GitHub 发布说明和提交消息将保存在 JSON 输出中，因此读者不必逐个获取每个页面。无法访问的源将被报告为未知，并且其状态保持不变，因此不会静默地跳过任何内容。

该命令是每周例行程序中确定性的一环（主管，2026-10-13）。一名评估员会读取新的项目，使用`rnd probe`来测试任何候选工具，使用`rnd search --exact`来检查库，并编写一份简短的排序报告：哪些需要归档，哪些需要尝试，哪些可以跳过。通过提交请求添加一个来源，并说明其重要性。

## 与其他工作室工具的关系

- **readouts** 是此工作台向其输送经验证成果的“书架”（见上文）。
- **research-os** 构建一个受控的、冻结的证据包，用于一个主题。一个决策所依赖的主题可以升级为 research-os 包，并链接到该条目。
- **repo-knowledge** 索引工作室自己的仓库；此库涵盖来自外部的知识。
- 在设计过程中收集的发现也应该包含在其中，以便它们能够超越产生它们的会话。

请参阅`python -m rnd tools`以获取完整的工具注册表，并参阅[docs/standards.md](docs/standards.md)以了解工作流程如何与工作室的工作流程标准进行比较。

## 安全与信任

——根据数据存储位置进行分类：
- **在此仓库内**（库：`--library`，否则：`$RND_ROOT`，否则为当前目录或其上级目录中的最近文件夹）。
包含 `entries/` 和 `instruments/` 的工作目录，否则执行检出操作。
软件包的运行范围为：`rnd new`（在 `entries/` 或 `instruments/` 下创建一个新文件，且仅创建一个）。
（覆盖），`rnd new-question`（`questions/`），`rnd new-experiment`，
`rnd runs record` 和 `rnd collect <name>`（`experiments/<name>/`），
`rnd claims assign`、`rnd reconcile` 和 `rnd sync`（索赔行和边界）
现有 Markdown 文件中的数字，`rnd change`（`changes/`），`rnd bump`
（通过临时文件实现 `mcptoolshop_rnd/__init__.py` 和 `CHANGELOG.md`）
在每个片段旁边，它还会删除它所使用的 `changes/` 片段。
    `rnd catalog sync` (`catalogs/<name>/catalog.json`), `rnd datapack build`
`datapacks/<name>/datapack.json` 和 `rnd layout`（`docs/layout.json`）。
- **索引：** `rnd.db`，或者由 `--db` 或 `$RND_DB` 给定的路径，加上
在构建过程中，它会在旁边创建一个临时文件 `.db.tmp`。`rnd build` 会将内容写入该文件。
以及所有读取索引的命令（`search`、`show`、`list`、`tools`、
    `stats`, `catalog`, `claims`, `questions`, `sql`, `runs`, `ledger`, `where`,
`probe` 首先会在源文件发生更改时重新构建。缓存未命中日志
`rnd.misses.jsonl` 位于它的旁边（请参见下文）。
- **您的主文件夹：**`rnd watch` 将其“已查看项目”文件写入 `--state`，否则
`$RND_WATCH_STATE`，否则 `~/.rnd/watch-state.json`（内置代码为）
`Path.home() / ".rnd" / "watch-state.json"`，它会在每次运行之间保留。相关数据会写入其旁边的 `.tmp` 文件中。
`--no-save` 会跳过写入操作。
- **此代码仓库之外的原始数据存储位置：**`rnd raw ingest`、`rnd raw private`和
`rnd raw relicense` 向公共存储区写入（`--public`，否则 `$RND_DATA`，
否则 `../rnd-data`，以及私有存储区（`--private`，否则 `$RND_DATA_PRIVATE`，否则 `../rnd-data-private`）
在库的旁边；当 `rnd raw` 在库外部运行时，`rnd-data-private`
在公共商店旁边。`rnd raw ingest` 还会放置
将每个大于 256 KB 的文件存储到 Blob 存储中，存储路径为文件夹中的 `blobs/`。
由 `$RND_DATA_STORE_D` 或公共存储中的 `"d"` 条目命名。
`store.local.json`（没有默认值；如果没有，则无法进行数据摄取）。数据块通过与其相邻的 `.tmp` 文件进行写入，并标记为只读。使用 `--link` 可以创建一个新的数据块。
创建一个指向源文件的硬链接，这样源文件也将变为只读状态（一个 blob）。
已经存在于商店中的商品会被单独处理，其来源也是如此；如果没有 `--link`
源文件未发生更改。`rnd raw ingest --update` 会删除某个运行中较早生成的小文件。
在写入新数据之前，先读取这两个存储区。`--dry-run` 不会写入任何数据。
- **只读，不可写：**`rnd --self-check`、`rnd readouts`（SQLite只读模式）、`rnd collect`源代码
克隆（`git show`）、`rnd raw verify`、`rnd datapack verify --copy`
`rnd runs record --from`、`rnd abmine`、`rnd similar`和`rnd digest`
这些程序都在内存中运行，不会在任何地方写入数据：既没有临时文件，也没有……
对工作目录、Git 索引或 `rnd.db` 进行更改。
- **运行的代码：**`rnd collect <name>`，无论是否包含`--check`，都会加载并运行。
`experiments/<name>/extract.py`（或该文件夹的 `collect.json` 模块）
从库（`mcptoolshop_rnd/collect.py:142-149`）中导入名称。Python 可能会
将该模块的字节码缓存在 `experiments/<name>/__pycache__/` 中。`rnd` 限制。
它会将内容写入 `experiments/<name>/`；它不会限制写入的内容。
模块本身的代码会执行，因此请仅在您信任的库中运行它。
- **在 `rnd` 命令之外：**该软件包还包含其他内容。
`mcptoolshop_rnd.localbuilders`，本地构建工具的集成。
实验。没有 `rnd` 命令可以运行它。请直接运行（例如：
`python -m mcptoolshop_rnd.localbuilders.runner`），在租用的机器上
该程序最初是为特定用途编写的，并且部分功能是作为 root 用户执行的。它能够创建、删除和修改指定路径下的文件所有者和权限。
其来电记录包括（工作、家庭、历史记录、虚拟环境、收据、日志）。
（报告、秘密目录和隔离检测路径），并且其评分器会在操作系统中使用一个临时文件夹。
系统临时文件夹，程序完成后会被删除。
- **数据未受影响：**没有任何 `rnd` 命令会对文件进行写入、删除或修改。
它不会存储任何凭据，也不会读取任何凭据。
- **网络：** 除了 `rnd catalog sync`、`rnd probe` 和 `rnd watch` 之外，均不使用。
它读取公共元数据，或者通过您自己的 `gh` 命令行界面调用 GitHub API。
运行这些程序时，请先登录。
- **权限：** 普通文件访问权限。无需提升权限即可执行任何 `rnd` 命令，并且没有后台服务。
- **仅本地使用的使用日志：** 不会收集任何数据，也不会将其发送到任何地方。当 `rnd search`
如果没有找到匹配项，它会将一行信息（UTC 时间和查询内容）附加到 `rnd.misses.jsonl`。
位于 `rnd.db` 旁边（在代码仓库中已忽略；带有 `--db foo.db`、`foo.misses.jsonl`）。
在其旁边，而不是`foo.db.misses.jsonl`，同样适用于`$RND_DB`）。设置
使用 `RND_NO_USAGE=1` 关闭它，并在任何时候删除 `.misses.jsonl` 文件。
现在该清理了。没有记录其他使用数据。
- **公共代码仓库的维护：** 每次提交代码之前，都会对代码库进行扫描，以检查是否存在……
主目录路径和操作员身份。

如[SECURITY.md](SECURITY.md)中所述，报告漏洞。

## 测试

```bash
bash verify.sh                               # tests, library check, index build, smoke
python -m unittest discover -s tests -t .    # tests only
```

## 状态和许可证

由工作室维护，并每天使用。代码：[MIT](LICENSE)。条目：CC BY 4.0。位于`catalogs/nvidia-skills/catalog.json`中的 NVIDIA 技能镜像
以该项目的许可证（代码为 Apache-2.0，技能文本为CC-BY-4.0）重现了来自[NVIDIA/skills](https://github.com/NVIDIA/skills)的技能名称和描述。

---

<p align="center">Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a></p>
