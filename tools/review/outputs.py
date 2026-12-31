"""Resolve each professional prompt's output forms from the template catalog."""

import re

from sdd_workflow.file_helper import FileHelper

# A title is a destination only where a prompt actually specifies one.
LABELS = {
    "spec": ("contract.json", "记录需求类型、范围、交付义务、验收标准和证据要求。"),
    "prototype": ("prototype.html", "涉及界面时，用独立的高保真交互原型明确工程交付的视觉与行为要求。"),
    "uat": ("uat.json", "由 QA 定义验收场景、前置条件、用户操作和预期结果。"),
    "test-design": ("测试方案与用例", "覆盖风险、测试条件、预期断言和反例。"),
    "governance": ("governance.json", "架构蓝图与仓库治理规范共用这份记录。"),
    "decision": ("决策记录", "可附在相关蓝图、治理规范、工程设计或调研结论中。"),
    "tasks": ("tasks.json", "记录任务、依赖、完成条件和验证覆盖。"),
    "research": ("<slug>.json", "记录技术结论、来源、适用条件和局限。"),
    "explore": ("package.json", "需要补充证据时，记录实验设计或演示规格。"),
    "bug": ("bug-package.json", "记录独立缺陷及复现依据。"),
    "acceptance": ("acceptance.json", "验收偏差仅追加到相关轮次，保留已有发现。"),
    "refactor": ("work-package.json", "记录重构目标、行为基线和允许的变更范围。"),
    "retirement": ("<plan_id>.json", "记录待确认的清理计划，保留排除项和未决项。"),
    "implement": ("工程设计与实现", "根据授权范围选择工程设计、契约或原生工程变更。"),
    "cleanup": ("清理变更", "仅对已确认的退役范围应用变更。"),
    "implement-rules": ("检查规则与测试", "将检查规格落实为规则代码和回归测试。"),
    "automate": ("自动化测试", "按项目现有布局交付自动化测试、夹具和运行入口。"),
    "experiment": ("实验与原始观测", "保留实验程序、配置、原始测量和日志。"),
    "demo": ("可运行演示", "提供启动、重置方式和模拟效果说明。"),
    "verify": ("验证证据", "记录实际测试版本、结果和证据。"),
    "audit": ("质量审计", "直接返回只读评估结果。"),
    "analyze": ("一致性报告", "所有分析共用的报告结构，插入适用 Guide 的比对段落。"),
    "analyze-requirements": ("需求一致性", "按范围选用，插入同一份一致性报告。"),
    "analyze-architecture": ("架构一致性", "按范围选用，插入同一份一致性报告。"),
    "analyze-tasks": ("任务一致性", "按范围选用，插入同一份一致性报告。"),
    "analyze-implementation": ("实现一致性", "按范围选用，插入同一份一致性报告。"),
}


def _template(files, name):
    # Only catalogued output assets directly inside templates/ can be served.
    if (
        not re.fullmatch(r"[a-z0-9_-]+-template\.[a-z0-9]+", name)
        or name == "agents-template.md"
    ):
        raise ValueError(f"Invalid output template: {name!r}")
    path = "templates/" + name
    raw = files.read_text(path)
    fmt = name.rsplit(".", 1)[1]
    if fmt == "md":
        fmt = "html" if name == "prototype-template.md" else "markdown"
    return dict(path=path, raw=raw, format=fmt)


def read_outputs(files: FileHelper, prompts):
    """Expose specialist forms on the Guide and in its parent Command's output tab."""
    templates, outputs = {}, {}
    for prompt in prompts:
        forms = outputs[prompt.key] = []
        for name in (*prompt.templates, *prompt.attachments):
            if name not in templates:
                templates[name] = _template(files, name)
            kind = "primary"
            if name in prompt.attachments:
                kind = "attachment"
            elif prompt.kind == "guide":
                kind = "guide"
            elif name == "acceptance-template.json":
                kind = "conditional"
            title, description = LABELS.get(name.split("-template.")[0], (name, ""))
            item = dict(
                file=name, title=title, owner=prompt.owner, kind=kind,
                description=description, source=prompt.key,
            )
            forms.append(item)
            if prompt.kind == "guide":
                outputs[prompt.parent].append(item)
    return templates, outputs
