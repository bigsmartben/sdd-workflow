# SDD Workflow

用户只需通过唯一的项目业务入口 `sdd-workflow` 表达目标，无需挑选角色、背诵步骤或记忆十余个垂直 Skill。系统由统一的需求分析师（Analyst）跨领域对齐需求并生产规格契约，由上下文隔离的独立 QA 负责规格评审与交付复验，由确定性 Workflow Engine 编排六个原生 Harness Role 推进八个逻辑阶段。参见 [Core 概览](docs/overview/core.md)、[产物契约](docs/reference/scenario-contracts.md) 与 [Role 与 Command 参考](docs/reference/agentic-sdd.md)。

首次使用请先完成[安装与初始化](#安装与初始化)，随后在编码助手（Harness）中直接调用 `sdd-workflow`。

## 运行架构

| 层级 | 核心职责 |
| --- | --- |
| **用户级引导（`sdd-init`）** | 通过 `uvx --from <approved-source> sdd install` 仅全局安装一次。负责项目级 Core 安装、`AGENTS.md` 受管入口机械初始化、原生 Role 适配与接入验证。 |
| **唯一项目业务 Skill（`sdd-workflow`）** | 唯一的用户入口（`workflow run sdd --input "goal=..."`），驱动 Engine 循环、按固定映射调用原生 Role，并以带来源证明（`--gate-source`）的严格选项呈现真人门禁。 |
| **六个原生 Harness Role** | `sdd-analyst`（需求分析师）、`sdd-architect`（架构师）、`sdd-planner`（工程规划师，取代原 `sdd-tasks`）、`sdd-implement`（软件工程师）、`sdd-qa`（独立 QA）、`sdd-cleanup`（显式退役清理执行者）。 |
| **14 个按需 Command 模块与 5 份专项 Guide** | 安装于 `.sdd/commands/` 与 `.sdd/commands/implement/guides/`（`FEATURE`、`BUGFIX`、`RESEARCH`、`DEMO`、`REFACTOR`），仅由所属 Role 按需加载，不注册为独立业务 Skill 或 Agent。 |
| **确定性 Workflow Engine** | 运行唯一内置 `workflows/sdd/workflow.yml`（`checkpoint_schema: 3`），强制严格选项门禁、多领域特征匹配与 Clarify→Specify 同步、只读确定性 `validate` 检查（`validate_contract`、`validate_qa_coverage`、`verify_authorization`、`compute_task_assignment`、`evaluate_cycle`、治理基线与准出守卫），支持有限预算与幂等恢复，零 `shell` 步骤，05–07 工程循环内零真人业务决策节点。 |

系统将真人交互收口为两种方式：（1）在当前对话中阅读精简摘要或体验交互原型，并用自然语言提出反馈；（2）在**三个独立、不可合并的强制门禁**上做显式严格选择（绝不从自然语言或沉默自动推断）：

1. **需求确认（Requirement Confirmation）**——在编写规格与原型之前，先确认精简需求摘要（目标、纳入/排除范围、约束与版本基线）。
2. **原型 / 非 UI 规格评审（Prototype / Spec Review）**——有界面变更时直接体验 `prototype.html`，无界面变更（`NOT_APPLICABLE`）时评审精简规格摘要；此步骤**仅冻结规格**（`REVIEW_APPROVAL`），不触发开发。
3. **独立交付授权（Delivery Authorization）**——在规格冻结后单独选择全量授权、两步法部分范围授权或暂缓开发（`DELIVERY_AUTHORIZATION`）。

工程工件（`contract.json`、只含验收预期的 `uat.json`、`tasks.json`、检查清单、`EVD-###` 与 `DEC-###`）定位为 Agent 与程序间版本化、受 Schema 校验且支持按 ID 按需读取（含纯数据版本化 `.sdd/contracts/domain-rules.json` 规则目录，覆盖 7 类需求与首批 12 个垂直领域）及受控原子更新的内部契约，日常评审无需人类通读工程文档（按需可查）。在进入规格冻结或专项工作包授权前，Engine 确定性校验与上下文隔离的独立 QA 会逐维检查已确认范围、交付义务、各适用领域及跨领域条件（每维均须 100% 且无未决关键项/冲突，能检出整域漏判、过期摘要与空证据），同时确保单一非 UI 需求不会附加无关必答题或虚构 HTML。纯治理、调研、缺陷或重构需求绝不虚构 Feature 契约或改写 `.sdd/feature.json`。

## 用 `sdd-workflow` 表达目标

在 Codex CLI 输入 `$sdd-workflow`（或在其他 Harness 使用对应 Skill 语法）并直接写出你的目标：

- **分析并完整交付新功能（阶段 01–07）**

  ```text
  给现有订单列表增加跨页 CSV 导出（包含订单号、下单时间、金额），帮我分析并开发。
  ```

  Analyst 先整理需求摘要供你完成**需求确认**；确认后再产出内部规格、UAT 与可体验原型并经 QA 独立评审；你在**原型 / 规格评审**中仅确认冻结，再在独立的**交付授权**中明确全量或部分范围授权；随后 Planner、Implementer 与 QA 在阶段 05–07 自主完成规划、开发、测试与授权内纠偏，无需反复打断你做业务决策。

- **仅梳理规格与原型，不进入开发（阶段 01–04）**

  ```text
  只梳理会员积分需求并输出原型，先不要开发。
  ```

  完成需求确认、QA 独立评审与真人确认冻结后直接结束，零工程授权询问，零 Planner/Implementer 调用与代码变更。

- **按已批准规则修复缺陷**

  ```text
  按已批准规则，登录失败五次应锁定，第六次还能登录，请修复。
  ```

  Analyst 登记 `F-###` 与复现证据，确认最小修复范围后进入统一的 Planner → Implementer（BUGFIX Guide）→ QA 复验闭环，产出修复前后回归对照证据。

- **组合需求：调研 + 可运行 Demo + 条件集成**

  ```text
  调研本地检索，做可运行 Demo，验证可行后再集成。
  ```

  分列研究、Demo 与条件集成三项义务；假设被证伪仅阻断依赖可行性的 `FEATURE`，独立 Demo 仍以真实运行验证，绝不以研究报告替代 Demo。

- **只读合规审计（零修改）**

  ```text
  只检查当前实现是否符合已批准规格，不要修改任何文件。
  ```

  `sdd-qa` 以严格只读 `speckit.converge(AUDIT)` 输出带范围与依据的偏差报告后直接结束，不写工单、不改代码、不索取修复授权。

- **显式领域对齐或退役资产清理**
  - 仅在明确提出领域对齐时由 `sdd-analyst` 执行 `speckit.align` 维护 `.sdd/memory/domain.md`（与普通流程严格隔离）。
  - 仅在明确提出清理时由 `sdd-cleanup` 执行 `speckit.cleanup(PLAN)` → 真人确认 → 基准提交复核 → `APPLY`，绝不自动触发。

详见[八阶段流程、门禁与中断恢复](docs/workflows/scenarios.md)。

## 安装与初始化

安装 `uv` 和 Git 后，通过一条 `uvx` 命令安装全局 `sdd-init` 引导 Skill（不向 `PATH` 添加全局命令）：

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

在目标 Harness（Codex、AGY、CodeBuddy 或 GitHub Copilot CLI）中打开仓库并调用 `sdd-init`，它将：

1. 安装锁定版本 Core 资产至 `.sdd/`（`.sdd/roles/`、`.sdd/commands/`、`.sdd/contracts/`、`.sdd/scripts/`、`.sdd/templates/` 与唯一项目 Skill `.sdd/skills/sdd-workflow/SKILL.md`）。
2. 机械初始化或增量更新 `AGENTS.md` 中的受管入口段落（保留用户自有内容；后续上位架构与治理维护归 `sdd-architect`）。
3. 依据 `contracts/roles.json` 生成六个原生 Harness Role 配置，清理未修改的旧版垂直 Skill 复制件（含 `sdd-tasks`），并验证发现与交接。

```text
请在当前仓库初始化 SDD Workflow：注册唯一业务入口 `sdd-workflow` 和六个原生 Role（`sdd-analyst`、`sdd-architect`、`sdd-planner`、`sdd-implement`、`sdd-qa`、`sdd-cleanup`），清理旧版垂直 Skill，并报告验证结果。
```

## 关于项目

本仓库是 `sdd-workbench` 中可独立安装的工作流子系统，配套项目包括 [SDD Terminal Workbench](https://github.com/bigsmartben/sdd-terminal-workbench) 与 [SDD Harness](https://github.com/bigsmartben/sdd-harness)。

参见[文档索引](docs/README.md)、[安装说明](docs/installation.md)、[快速上手](docs/quickstart.md)、[八阶段场景与恢复](docs/workflows/scenarios.md)、[产物契约](docs/reference/scenario-contracts.md)、[CLI 协议](docs/workflows/cli.md)和[原地升级说明](docs/upgrade.md)。
原项目署名见 [NOTICE.md](NOTICE.md)，许可证见 [LICENSE](LICENSE)。
其他语言：[English](README.md)。
