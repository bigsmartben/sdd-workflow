# SDD Workflow

SDD Workflow 提供十个用于规格驱动开发的 Skill，以及可暂停和恢复的工作流。
引擎保存执行进度，编码助手（Harness）执行 Skill 并回报结果。Core 不会安装或启动编码助手。

安装 `uv` 和 Git 后，只需一条 `uvx` 命令即可安装全局引导 Skill，无需先安装项目 CLI。请选择本仓库已验证的提交或标签：

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

在 Harness 中打开项目并调用 `sdd-init`。它会将 Core 安装到 `.sdd/`，
初始化或更新仓库根目录的 `AGENTS.md`，按当前 Harness 的约定注册这些 Skill，
并验证工作流交接。不需要向 `PATH` 添加命令。

主流程为 **Specify → 人工审核 → Task → Implement**。Specify 冻结需求、原型和验收契约；
Task 生成可追溯的工作包；Implement 自主选择技术方案，完成工作并记录验收证据。

需要对齐时，单独调用 `sdd-align`。谈需求时用用户看到的界面和用例，谈方案时用项目的组件、
数据流和时序。对齐后，可将用户确认的用语，以及仓库已采纳的规格、原型或架构文档中已明确的术语，
写入 `.sdd/memory/domain.md`。来自文档的词义保留适用范围并注明出处；对齐不推进主流程。

需要按场景做事实取证或技术选型调研时，可单独调用 `sdd-research`，受宪章约束并支持
Greenfield、Brownfield 与 Hybrid 仓库，按 `SYS/SUB/CMP/MOD` 四级颗粒度输出数据模型、
接口契约、接口序列图与覆盖率盲区基线，或通过 `TECH` 模板输出带来源与时效性的技术选型对比快照。

参见[安装说明](docs/installation.md)、[快速上手](docs/quickstart.md)和[升级说明](docs/upgrade.md)。
原项目署名见 [NOTICE.md](NOTICE.md)，许可证见 [LICENSE](LICENSE)。
其他语言：[English](README.md) · [日本語](README.ja.md) · [한국어](README.ko.md)。
