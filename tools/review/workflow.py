"""Build the review graph from the workflow's nested control flow."""

import json
import re

import yaml

from sdd_workflow.core.roles import RoleRegistry

PENDING = "译文待更新"
CONTROL = {"if": "route", "switch": "route", "while": "cycle", "do-while": "cycle"}
CHILDREN = ("steps", "then", "else", "cases", "default")


def step_rows(steps, trail=()):
    for step in steps:
        yield step, trail
        for key, value in step.items():
            if key == "cases":
                for case, branch in value.items():
                    yield from step_rows(branch, (*trail, (step["id"], case)))
            elif key in CHILDREN and isinstance(value, list):
                yield from step_rows(value, (*trail, (step["id"], key)))


def _connect(nodes, steps, outcomes):
    ids = {n["id"]: n["i"] for n in nodes}

    def edge(i, target, label="", detail=""):
        nodes[i]["edges"].append([target, label, detail])
        if isinstance(target, int):
            nodes[target]["incoming"].append(i)

    def sequence(items, after):
        # Work backwards so each branch rejoins at its enclosing continuation.
        for s in reversed(items):
            i, kind = ids[s["id"]], s["type"]
            if kind == "if":
                edge(i, sequence(s["then"], after), "是")
                edge(i, sequence(s.get("else", []), after), "否")
            elif kind == "switch":
                targets = {}
                for code, branch in s["cases"].items():
                    targets.setdefault(sequence(branch, after), []).append(str(code))
                for target, codes in targets.items():
                    label = (
                        " / ".join(outcomes.get(c, c) for c in codes)
                        if len(codes) < 4
                        else f"其余 {len(codes)} 项"
                    )
                    edge(i, target, label, " · ".join(codes))
                if "default" in s:
                    edge(i, sequence(s["default"], after), "默认")
                else:
                    edge(
                        i,
                        "fail" if s.get("on_unmatched") == "fail" else after,
                        "未匹配",
                    )
            elif kind in ("do-while", "while"):
                first = sequence(s["steps"], i)
                edge(i, first, "继续")
                fail = s.get("on_exhausted") == "fail"
                edge(i, after, "退出" if fail else "退出或达上限")
                failures = [
                    label
                    for flag, label in (
                        (s.get("progress_key"), "无进展"),
                        (fail, "超限"),
                    )
                    if flag
                ]
                if failures:
                    edge(i, "fail", "或".join(failures))
                if kind == "do-while":
                    after = first
                    continue
            elif kind == "gate":
                edge(i, after, "响应")
                reject = s.get("on_reject", "abort")
                edge(i, {"abort": "abort", "retry": i, "skip": after}[reject], "拒绝")
            elif kind in ("command", "validate", "prompt"):
                edge(i, after)
            else:
                raise ValueError(f"Unsupported control flow: {s['id']} ({kind})")
            after = i
        return after

    edge(0, sequence(steps, "end"))


def mermaid(nodes):
    def label(value):
        return re.sub(r"[^\w .·？/、-]", "", value)

    lines = ["flowchart TB"]
    shapes = {
        "route": "{{%s}}",
        "cycle": "{{%s}}",
        "entry": "([%s])",
        "gate": "([%s])",
        "validate": "[%s]",
        "command": "(%s)",
        "prompt": "(%s)",
    }
    for n in nodes:
        i, kind = n["i"], CONTROL.get(n["type"], n["type"])
        lines.append(f"  %% N{i:03} {n['id']}")
        caption = shapes[kind] % f'"{i:03} · {label(n["label"])}"'
        lines.append(f"  N{i:03}{caption}:::{kind}")
    lines.append('  FIN(["结束"]):::entry')
    for n in nodes:
        for target, caption, detail in n["edges"]:
            i = n["i"]
            if detail:
                lines.append(f"  %% {label(detail)}")
            arrow = "-->"
            if target == "end":
                dest = "FIN"
            elif isinstance(target, int):
                dest = f"N{target:03}"
            else:
                stop = "中止" if target == "abort" else "失败"
                dest = f'F{i}(["{stop}"]):::failed'
                arrow = "-.->"
            text = f'|"{label(caption)}"|' if caption else ""
            lines.append(f"  N{i:03} {arrow}{text} {dest}")
    for kind, fill, text, border in (
        ("entry", "#164f47", "#ffffff", "#164f47"),
        ("command", "#e1f6ec", "#105844", "#4d9d82"),
        ("gate", "#fff4dc", "#814b11", "#d09a45"),
        ("validate", "#e9f1ff", "#24496e", "#6f9bc8"),
        ("route", "#f4f6f9", "#394957", "#99a9b7"),
        ("cycle", "#f1edff", "#563d91", "#9581c9"),
        ("failed", "#fff1ef", "#943e35", "#ce8275"),
    ):
        lines.append(
            f"  classDef {kind} fill:{fill},stroke:{border},color:{text},stroke-width:1.5px"
        )
    return "\n".join(lines) + "\n"


def workflow(source: str, registry: RoleRegistry, labels, translations, validator):
    config = yaml.safe_load(source)
    header = dict(
        config["workflow"],
        inputs=config["inputs"],
        steps=[s["id"] for s in config["steps"]],
    )
    locations = {
        m[1]: i
        for i, line in enumerate(source.splitlines(), 1)
        if (m := re.match(r"""^\s*-\s+id:\s*['"]?([\w.-]+)""", line))
    }
    entry = dict(
        id="entry",
        group="工作流入口",
        type="entry",
        title="启动与恢复工作流",
        label="工作流入口",
        role="Harness",
        op="entry",
        mode=header["entry_skill"],
        raw=config["inputs"],
        out="执行请求、决策、检查点或最终报告",
        line=1,
    )
    nodes = [
        dict(entry, i=0, links=[], refs=[], cons=[], parents=[], edges=[], incoming=[])
    ]
    group = "工作流"
    for step, trail in step_rows(config["steps"]):
        key, kind = step["id"], step["type"]
        if not re.fullmatch(r"[\w.-]+", key) or key in ("entry", "overview"):
            raise ValueError(f"Invalid review step ID: {key}")
        group = labels["stages"].get(key, group)
        raw = {k: v for k, v in step.items() if k not in CHILDREN}
        if "cases" in step:
            raw["branches"] = list(step["cases"])
        title = labels["titles"].get(key, key)
        node = dict(
            id=key,
            i=len(nodes),
            group=group,
            type=kind,
            title=title,
            label=title,
            raw=raw,
            role="Engine",
            mode="",
            op="",
            line=locations.get(key, 1),
            out="条件判断、分支选择或循环状态",
            parents=[p for p, _ in trail],
            trail=trail,
            refs=[],
            cons=[],
            links=[],
            incoming=[],
            edges=[],
        )
        if kind == "command":
            command = registry.commands[step["command"]]
            mode = step.get("mode", command.default_mode)
            contract = command.modes[mode]
            names = re.findall(
                r'"([\w.-]+)"\s*:', str(step.get("input", {}).get("args", ""))
            )
            node.update(
                role=command.role,
                mode=mode,
                op=command.operation,
                read=contract.reads,
                write=contract.writes,
                out=labels["outputs"].get(mode, contract.description),
                params=[
                    [k, labels["parameters"].get(k, k)] for k in dict.fromkeys(names)
                ],
            )
        elif kind == "validate":
            check = step["check"]
            description, short = labels["checks"].get(check, [check, check])
            line = next(
                (
                    j
                    for j, s in enumerate(validator.splitlines(), 1)
                    if "if check_name" in s and f'"{check}"' in s
                ),
                None,
            )
            node.update(
                title=description, label=short, py=line, out="检查结果与结构化数据"
            )
        elif kind in ("gate", "prompt"):
            msg = step.get("message", step.get("prompt", ""))
            node.update(
                role="用户 · Harness" if kind == "gate" else "Harness",
                out="用户选择或反馈及持久化记录" if kind == "gate" else "响应",
                zh=translations.get(msg, PENDING),
            )
        elif kind in CONTROL and kind != "switch":
            node["label"] += "？"
        nodes.append(node)
    index = {n["id"]: n for n in nodes}
    if len(nodes) != len(index):
        raise ValueError("Workflow step IDs must be unique")
    for node in nodes[1:]:
        for key in dict.fromkeys(
            re.findall(r"steps\.([\w-]+)\.", json.dumps(node["raw"]))
        ):
            if key in index:
                node["refs"].append(key)
                index[key]["cons"].append(node["id"])
                if node["type"] == "validate":
                    index[key]["links"].append(node["id"])
    _connect(nodes, config["steps"], labels["outcomes"])
    return dict(
        nodes=nodes, version=header["version"], wfHeader=header, mmd=mermaid(nodes)
    )
