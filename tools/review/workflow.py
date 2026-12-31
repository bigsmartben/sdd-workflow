"""Build the review graph from nested control flow or decision-table flows."""

import json
import re

import yaml

from sdd_workflow.core.roles import RoleRegistry

PENDING = "译文待更新"
CONTROL = {
    "if": "route",
    "switch": "route",
    "decide": "route",
    "scenario": "route",
    "while": "cycle",
    "do-while": "cycle",
}
CHILDREN = ("steps", "then", "else", "cases", "default")


def _literal_options(spec):
    if isinstance(spec, list):
        return [str(x) for x in spec]
    if isinstance(spec, dict) and isinstance(spec.get("$case"), list):
        seen = []
        for item in spec["$case"]:
            if isinstance(item, dict) and isinstance(item.get("value"), list):
                for choice in item["value"]:
                    text = str(choice)
                    if text not in seen:
                        seen.append(text)
        return seen
    return spec


def _artifact_producers(artifacts: dict) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for name, spec in (artifacts or {}).items():
        if not isinstance(spec, dict):
            continue
        states: list[str] = []
        for prod in spec.get("producers") or []:
            st = prod.get("state") if isinstance(prod, dict) else None
            if isinstance(st, str) and st not in states:
                states.append(st)
        for st in re.findall(r"steps\.([\w-]+)\.", json.dumps(spec)):
            if st not in states:
                states.append(st)
        mapping[name] = states
    return mapping


def step_rows(steps, trail=()):
    for step in steps:
        if step.get("type") == "flow" and isinstance(step.get("states"), dict):
            loop_trail: dict[str, list[tuple[str, str]]] = {}
            for loop_id, loop in (step.get("loops") or {}).items():
                if isinstance(loop, dict):
                    entry = loop.get("entry", loop_id)
                    for member in loop.get("states") or []:
                        if isinstance(member, str):
                            loop_trail.setdefault(member, []).append((entry, loop_id))
            for state_id, state in step["states"].items():
                if not isinstance(state, dict):
                    continue
                row = {"id": state_id, **state}
                row.setdefault("type", "command")
                yield row, (*trail, *loop_trail.get(state_id, ()))
            continue
        yield step, trail
        for key, value in step.items():
            if key == "cases":
                for case, branch in value.items():
                    yield from step_rows(branch, (*trail, (step["id"], case)))
            elif key in CHILDREN and isinstance(value, list):
                yield from step_rows(value, (*trail, (step["id"], key)))


def _connect_flow(nodes, ids, flow_step, after, outcomes, edge):
    states = flow_step.get("states") or {}
    rows = [r for r in (flow_step.get("scenarios") or {}).get("rows") or [] if isinstance(r, dict)]

    def targets_of(spec):
        if isinstance(spec, str):
            if spec == "end":
                return [after]
            if spec in ("fail", "abort"):
                return [spec]
            if spec.startswith("$scenario."):
                col = spec.split(".", 2)[1]
                out = []
                for row in rows:
                    dst = row.get(col)
                    if isinstance(dst, str) and dst in ids and ids[dst] not in out:
                        out.append(ids[dst])
                return out
            return [ids[spec]] if spec in ids else [after]
        if isinstance(spec, dict) and "to" in spec:
            return targets_of(spec["to"])
        if isinstance(spec, list):
            out = []
            for item in spec:
                if isinstance(item, dict) and "to" in item:
                    for dst in targets_of(item["to"]):
                        if dst not in out:
                            out.append(dst)
            return out
        return [after]

    for state_id, st in states.items():
        if not isinstance(st, dict) or state_id not in ids:
            continue
        i = ids[state_id]
        kind = st.get("type", "command")
        table = st.get("transitions") if isinstance(st.get("transitions"), dict) else st.get("on")
        if kind == "decide":
            rules = [r for r in (st.get("rules") or []) if isinstance(r, dict) and "to" in r]
            two_way = len(rules) == 2 and "when" in rules[0] and "when" not in rules[1]
            for idx, rule in enumerate(rules):
                if two_way:
                    caption = "是" if idx == 0 else "否"
                elif "when" not in rule:
                    caption = "默认"
                else:
                    caption = f"分支 {idx + 1}"
                for dst in targets_of(rule["to"]):
                    edge(i, dst, caption)
        elif kind == "scenario":
            for dst in targets_of(st.get("next", "end")):
                edge(i, dst, "匹配场景")
            if st.get("on_unmatched", "fail") == "fail":
                edge(i, "fail", "未匹配")
        elif kind in ("gate", "prompt"):
            if "next" in st:
                for dst in targets_of(st["next"]):
                    edge(i, dst, "响应")
            elif isinstance(table, dict):
                grouped = {}
                for code, spec in table.items():
                    for dst in targets_of(spec):
                        grouped.setdefault(dst, []).append(str(code))
                for dst, codes in grouped.items():
                    label = "其余" if codes == ["*"] else " / ".join(codes[:3]) if len(codes) < 4 else f"其余 {len(codes)} 项"
                    edge(i, dst, label, " · ".join(codes))
            if kind == "gate":
                reject = st.get("on_reject", "abort")
                edge(i, {"abort": "abort", "retry": i, "skip": after}[reject], "拒绝")
        else:
            if "next" in st:
                for dst in targets_of(st["next"]):
                    edge(i, dst)
            elif isinstance(table, dict):
                grouped = {}
                for code, spec in table.items():
                    for dst in targets_of(spec):
                        grouped.setdefault(dst, []).append(str(code))
                for dst, codes in grouped.items():
                    if codes == ["*"]:
                        label = "默认"
                    elif len(codes) < 4:
                        label = " / ".join(outcomes.get(c, c) for c in codes)
                    else:
                        label = f"其余 {len(codes)} 项"
                    edge(i, dst, label, " · ".join(codes))
            else:
                edge(i, after)

    for loop in (flow_step.get("loops") or {}).values():
        if not isinstance(loop, dict):
            continue
        entry = loop.get("entry")
        if not isinstance(entry, str) or entry not in ids:
            continue
        exhausted = loop.get("on_exhausted", "fail")
        if isinstance(exhausted, dict) and isinstance(exhausted.get("exit"), str) and exhausted["exit"] in ids:
            edge(ids[entry], ids[exhausted["exit"]], "达上限")
            if loop.get("progress") is not None:
                edge(ids[entry], "fail", "无进展")
        else:
            failures = [
                label
                for flag, label in (
                    (loop.get("progress") is not None, "无进展"),
                    (exhausted == "fail", "超限"),
                )
                if flag
            ]
            if failures:
                edge(ids[entry], "fail", "或".join(failures))

    start = flow_step.get("start")
    return ids[start] if isinstance(start, str) and start in ids else after


def _connect(nodes, steps, outcomes):
    ids = {n["id"]: n["i"] for n in nodes}

    def edge(i, target, label="", detail=""):
        nodes[i]["edges"].append([target, label, detail])
        if isinstance(target, int):
            nodes[target]["incoming"].append(i)

    def sequence(items, after):
        # Work backwards so each branch rejoins at its enclosing continuation.
        for s in reversed(items):
            kind = s.get("type", "command")
            if kind == "flow" and isinstance(s.get("states"), dict):
                after = _connect_flow(nodes, ids, s, after, outcomes, edge)
                continue
            i = ids[s["id"]]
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
    locations: dict[str, int] = {}
    for i, line in enumerate(source.splitlines(), 1):
        if m := re.match(r"""^\s*-\s+id:\s*['"]?([\w.-]+)""", line):
            locations[m[1]] = i
        elif m := re.match(r"""^\s{6}(['"]?)([\w.-]+)\1:\s*(?:#.*)?$""", line):
            locations.setdefault(m[2], i)
    artifact_sources: dict[str, list[str]] = {}
    for top in config["steps"]:
        if isinstance(top, dict) and top.get("type") == "flow":
            artifact_sources.update(_artifact_producers(top.get("artifacts") or {}))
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
        if "params" in step and "input" not in raw:
            raw["input"] = step["params"]
        if kind == "gate" and not isinstance(raw.get("options"), list) and "options" in raw:
            raw["options"] = _literal_options(raw["options"])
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
            if isinstance(step.get("params"), dict):
                names = list(step["params"])
            else:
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
            raw_msg = step.get("message", step.get("prompt", ""))
            msg = raw_msg if isinstance(raw_msg, str) else json.dumps(raw_msg, ensure_ascii=False)
            raw["message"] = msg
            node.update(
                role="用户 · Harness" if kind == "gate" else "Harness",
                out="用户选择或反馈及持久化记录" if kind == "gate" else "响应",
                zh=translations.get(msg, PENDING),
            )
        elif kind in CONTROL and kind not in ("switch", "scenario"):
            node["label"] += "？"
        nodes.append(node)
    index = {n["id"]: n for n in nodes}
    if len(nodes) != len(index):
        raise ValueError("Workflow step IDs must be unique")
    for node in nodes[1:]:
        serialized = json.dumps(node["raw"])
        ref_ids = list(re.findall(r"steps\.([\w-]+)\.", serialized))
        for art in re.findall(r"(?:\$|\"\$ref\":\s*\")([\w-]+)\.", serialized):
            ref_ids.extend(artifact_sources.get(art, ()))
        for key in dict.fromkeys(ref_ids):
            if key in index and key != node["id"]:
                node["refs"].append(key)
                index[key]["cons"].append(node["id"])
                if node["type"] == "validate" and node["id"] not in index[key]["links"]:
                    index[key]["links"].append(node["id"])
    _connect(nodes, config["steps"], labels["outcomes"])
    return dict(
        nodes=nodes, version=header["version"], wfHeader=header, mmd=mermaid(nodes)
    )
