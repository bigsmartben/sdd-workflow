"use strict";
const view = document.body.dataset.view;
const pages = {
    roles: "role-command.html",
    workflow: "review.html",
    skill: "sdd-init.html",
    project: "sdd-workflow.html",
};

const $ = (x) => document.querySelector(x),
    D = window.reviewData,
    N = D.nodes,
    by = Object.fromEntries(N.map((n) => [n.id, n])),
    dlg = $("dialog"),
    esc = (x) =>
        String(x ?? "")
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#39;"),
    json = (x) => JSON.stringify(x, null, 2),
    paths = {
        logo: "M5 6h6m2 0a3 3 0 1 0 6 0 3 3 0 1 0-6 0ZM5 6v8q0 4 4 4h4m0 0a3 3 0 1 0 6 0 3 3 0 1 0-6 0ZM3 6h4M5 4v4",
        menu: "M3 6h18M3 12h18M3 18h18",
        search: "M18 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 5 6",
        note: "M20 5v11a2 2 0 0 1-2 2H9l-6 4V5a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2ZM8 9h8M8 13h5",
        add: "M20 5v11a2 2 0 0 1-2 2H9l-6 4V5a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2ZM8 10h7m-3.5-3.5v7",
        down: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
        prev: "m15 5-7 7 7 7",
        next: "m9 5 7 7-7 7",
        tick: "m4 12 5 5L20 6",
        input: "M4 12h12m-5-5 5 5-5 5M7 4h13v16H7",
        role: "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0Zm-12 14c0-10 16-10 16 0",
        command: "M3 4h18v16H3ZM7 9l3 3-3 3m6 0h4",
        output: "M8 12h13m-5-5 5 5-5 5M15 4H3v16h12",
        linter: "M12 2 3 6v6q1 7 9 10 8-3 9-10V6ZM8 12l3 3 5-6",
        source: "m8 6-6 6 6 6m8-12 6 6-6 6M14 3l-4 18",
    };
function ic(s) {
    return (
        '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="' +
        paths[s] +
        '"/></svg>'
    );
}
$(".logo").innerHTML = ic("logo");
$("#menu").innerHTML = ic("menu");
$(".search").insertAdjacentHTML("afterbegin", ic("search"));
$("#exp").insertAdjacentHTML("afterbegin", ic("down"));
// A running server can still hold the previous Python model after a source edit.
const roles = D.runtimeRoles ?? Object.fromEntries(
        D.tree.filter((n) => n.kind === "role").map((n) => [n.key, n.title]),
    ),
    types = {
        gate: "人工决策",
        command: "命令调用",
        entry: "入口提示词",
        validate: "确定性检查",
    },
    tabs = ["Input", "Role", "Command", "Output", "Verify"],
    group = (n) => types[n.type] || "流程控制",
    isPrompt = (n) => ["gate", "command", "entry"].includes(n.type),
    prompts = N.filter(isPrompt);
function keys(n) {
    return [n.op, n.role, ...(n.guides || [])].filter((x) => D.docs[x]);
}

const T = D.tree,
    skill = D.skill,
    skillView = { skill, project: D.projectSkill }[view],
    treeBy = Object.fromEntries(T.map((n) => [n.key, n])),
    runtimeLinks = D.runtimeLinks ?? Object.fromEntries(T.map((n) => [n.key, n.key])),
    all = [...T, ...N, skill],
    tree = (n) => n.type === "tree",
    // Reuse entry/2 notes, progress and deep links from the workflow Command tab.
    pageOf = (n, t) => {
        if (n === skill) return "skill";
        if (n === by.entry && (t ?? 2) === 2 && view !== "workflow")
            return "project";
        return tree(n) ? "roles" : "workflow";
    },
    overview = {
        id: "overview",
        type: "map",
        title: "工作流总览",
        op: "",
        role: "",
        line: 1,
        raw: D.wfHeader,
        group: "流程地图",
    };
for (const n of [...T, overview, skill]) by[n.id] = n;
paths.skill = "M12 3 3 8l9 5 9-5-9-5ZM3 12l9 5 9-5M3 16l9 5 9-5";
paths.map = "M4 4h6v6H4ZM14 14h6v6h-6ZM7 10v7h7M14 7h6M17 4v6";
paths.gate = "M12 2 22 12 12 22 2 12Z";
paths.chev = "m8 5 7 7-7 7";
paths.jump = "M5 19 19 5M5 5h14v14";
const roleFields = ["核心价值", "专业职责", "判断原则", "职责边界"],
    cmdFields = ["Input", "What", "Output", "Constraints", "How to Verify"];
const roleAsk = [
    "该角色解决什么核心问题？",
    "跨场景需要持续承担哪些责任？",
    "目标之间发生冲突时，依据什么取舍？",
    "哪些工作与决策应留给其他角色或用户？",
];
const cmdAsk = [
    "哪些输入、版本和授权是本次工作必需的？",
    "该场景兑现了上位角色的哪项职责？",
    "交付物、返回结果、证据与写入归属是否清晰？",
    "哪些限制仅适用于本场景？是否与上位原则重复或冲突？",
    "什么证据可以证明交付，哪些判断仍需要角色或用户作出？",
];
const shortNames = { role: "角色", command: "命令", guide: "指南" };
function fields(n) {
    if (n.kind === "role") return roleFields;
    if (n.kind === "command") return cmdFields;
    return n.kind === "guide" && n.outputs?.length ? ["Output"] : [];
}
const isOutput = (n, t) => tree(n) && fields(n)[t - 1] === "Output";
const templatePart = (o) => "template:" + o.file;
const field = (n = cur, t = tab) =>
    tree(n)
        ? t === 0
            ? "正文"
            : t === 6
              ? "运行时绑定"
              : fields(n)[t - 1]
        : n === overview
          ? "流程总览"
          : n === by.entry && t === 2
            ? "技能正文"
            : tabs[t];
const parentOf = (n) => treeBy[n.role],
    direct = (n) => T.filter((x) => x.role === n.key);
const storeKey = "sdd.review.live." + D.project;
const countKind = (kind) => T.filter((n) => n.kind === kind).length;
for (const opt of $("#reviewType").options)
    if (shortNames[opt.value])
        opt.textContent = shortNames[opt.value] + " · " + countKind(opt.value);
const countSteps = (type) => N.filter((n) => n.type === type).length;
const docsText = (k) =>
    [D.docs[k]?.raw, ...(D.docs[k]?.blocks || []).map((i) => D.zh[i])].join(
        " ",
    );
for (const n of all)
    n.search = [
        n.id,
        n.name,
        n.group,
        n.title,
        n.role,
        n.owner,
        treeBy[n.role]?.title,
        roles[n.role],
        n.op,
        n.mode,
        n.zh,
        n.raw.message,
        n.raw.check,
        n.out,
        ...(n.outputs || []).flatMap((o) => [o.file, o.title, o.description]),
        ...(tree(n) ? [n.key] : keys(n)).map(docsText),
    ]
        .join(" ")
        .toLowerCase();
let state = { notes: {}, done: {}, history: [] },
    local = true,
    lang = "both",
    visible = [],
    cur = T[0],
    tab = 0,
    guide = "",
    output,
    showSource = false,
    timer,
    folded = new Set(T.filter((n) => n.kind === "command" && direct(n).length).map((n) => n.key)),
    lastTree = T[0].id,
    lastFlow = "overview";
const navEl = $("nav"),
    qEl = $("#q"),
    statusEl = $("#status"),
    kindEl = $("#kind");
// Preserve the quoted source when an edit makes the original target ambiguous.
function locate(x) {
    const n = Object.hasOwn(by, x.node) ? by[x.node] : null;
    if (
        !n ||
        !Number.isInteger(x.tab) ||
        x.tab < 0 ||
        (tree(n) ? x.tab !== 6 && x.tab > fields(n).length : x.tab > 4)
    )
        return null;
    if (x.guide && !keys(n).includes(x.guide)) return null;
    if (x.part === "whole") return x;
    if (x.part.startsWith("template:")) {
        if (!isOutput(n, x.tab) || x.guide) return null;
        const item = n.outputs?.find((o) => templatePart(o) === x.part);
        const doc = item && D.templates[item.file];
        return doc &&
            x.doc === item.file &&
            x.source === doc.path &&
            x.digest === doc.digest
            ? x
            : null;
    }
    if (x.part === "message") return x.en === n.raw.message ? x : null;
    if (x.part === "choices") return n.type === "gate" ? x : null;
    let texts, prefix;
    if (x.part.startsWith("option") && n.type === "gate") {
        texts = options(n);
        prefix = "option";
    } else if (/^b\d+$/.test(x.part) && D.docs[x.doc]) {
        if (
            x.doc !== (tree(n) ? n.key : x.tab === 1 ? n.role : x.guide || n.op)
        )
            return null;
        texts = D.docs[x.doc].blocks.map((i) => D.en[i]);
        prefix = "b";
    } else return null;
    let i = Number(x.part.slice(prefix.length));
    if (texts[i] !== x.en) {
        i = texts.indexOf(x.en);
        if (i < 0 || texts.lastIndexOf(x.en) !== i) return null;
    }
    const part = prefix + i;
    return {
        ...x,
        part,
        id: [x.node, x.tab, x.guide, part].join("|"),
        line: n.line,
    };
}
function mergeRecords(base, records, reviewed) {
    const next = structuredClone(base);
    for (const id of reviewed) {
        if (typeof id !== "string") throw Error();
        if (Object.hasOwn(by, id)) next.done[id] = true;
    }
    const archived = new Set(next.history.map(json));
    for (const record of records) {
        if (
            [
                "node",
                "guide",
                "part",
                "zh",
                "en",
                "kind",
                "body",
                "source",
                "title",
                "field",
                "doc",
            ].some((k) => typeof record[k] !== "string") ||
            !Number.isInteger(record.tab) ||
            !/^(whole|b\d+|message|choices|option\d+|template:[\w.-]+)$/.test(
                record.part,
            ) ||
            record.id !==
                [record.node, record.tab, record.guide, record.part].join("|")
        )
            throw Error();
        const current = locate(record);
        if (current && !next.notes[current.id]) {
            next.notes[current.id] = current;
        } else if (!current || json(next.notes[current.id]) !== json(current)) {
            if (!archived.has(json(record))) {
                next.history.push(record);
                archived.add(json(record));
            }
        }
    }
    return next;
}
function restoreState(raw) {
    const saved = JSON.parse(raw);
    return mergeRecords(
        { notes: {}, done: {}, history: [] },
        [...Object.values(saved.notes), ...(saved.history || [])],
        Object.keys(saved.done),
    );
}
try {
    const raw =
        localStorage.getItem(storeKey) ||
        localStorage.getItem("sdd.review.1d775e65030f");
    if (raw) state = restoreState(raw);
} catch {
    local = false;
}
window.addEventListener("storage", (e) => {
    if (e.key !== storeKey || !e.newValue) return;
    try {
        state = restoreState(e.newValue);
        nav();
        render();
    } catch {
        local = false;
        saved();
    }
});
function save() {
    try {
        localStorage.setItem(storeKey, json(state));
        local = true;
    } catch {
        local = false;
    }
    saved();
}
function saved() {
    document.body.classList.toggle("unsaved", !local);
    $("#saved").className = local ? "dim" : "bad";
    $("#saved").textContent = local ? "保存在本机" : "本机保存不可用，请导出";
}
function toast(s) {
    clearTimeout(timer);
    $("#toast").hidden = false;
    $("#toast").textContent = s;
    timer = setTimeout(() => ($("#toast").hidden = true), 2800);
}
function notes(id = cur.id) {
    return Object.values(state.notes).filter((x) => x.node === id);
}
const pad = (i) => String(i).padStart(2, "0"),
    navID = (n) => (isPrompt(n) ? pad(prompts.indexOf(n) + 1) : "L" + n.line);
function filter(n) {
    if (tree(n)) {
        const k = $("#reviewType").value;
        return k === "all" || k === n.kind;
    }
    const k = kindEl.value;
    return (
        k === "all" ||
        (k === "prompt"
            ? isPrompt(n)
            : k === "route"
              ? !types[n.type]
              : k === n.type)
    );
}
function match(n) {
    const s = statusEl.value,
        q = qEl.value.trim().toLowerCase();
    return (
        filter(n) &&
        n.search.includes(q) &&
        (s === "all" ||
            (s === "note"
                ? notes(n.id).length
                : s === "done"
                  ? state.done[n.id]
                  : !state.done[n.id]))
    );
}
function charCount(n) {
    const count = D.docs[n.key].characters.toLocaleString("zh-CN");
    const hint = "英文提示词正文的非空白字符数，含 Markdown 标记，不含译文和下级条目";
    return (
        '<small class="promptSize" title="' +
        hint +
        '">' +
        count +
        " 字</small>"
    );
}
function treeRow(n) {
    const has = direct(n).length > 0;
    const title = esc(n.title);
    const name = '<span class="nodeName">' + esc(n.name) + "</span>";
    const row =
        '<button class="navitem ' +
        (cur.id === n.id ? "active" : "") +
        '" data-key="' +
        n.key +
        '" title="' +
        esc(n.name) +
        '" ' +
        (cur.id === n.id ? 'aria-current="page"' : "") +
        " onclick=\"go('" +
        n.id +
        "')\"><span>" +
        title +
        charCount(n) +
        "</span>" +
        name +
        (state.done[n.id] ? '<i class="check">' + ic("tick") + "</i>" : "") +
        (notes(n.id).length ? '<i class="dot"></i>' : "") +
        "</button>";
    if (!has) return row;
    const open = !folded.has(n.key) || filtered();
    return (
        '<div class="rootline"><button class="fold" aria-label="' +
        (open ? "折叠" : "展开") +
        title +
        '" aria-expanded="' +
        open +
        '" onclick="fold(\'' +
        n.key +
        "')\">" +
        ic("next") +
        "</button>" +
        row +
        "</div>"
    );
}
function filtered() {
    return (
        qEl.value.trim() ||
        statusEl.value !== "all" ||
        $("#reviewType").value !== "all"
    );
}
function fold(k) {
    if (filtered()) {
        reset();
    }
    if (folded.has(k)) folded.delete(k);
    else folded.add(k);
    nav();
}
function foldAll() {
    if (filtered()) reset();
    folded = folded.size
        ? new Set()
        : new Set(T.filter((n) => direct(n).length).map((n) => n.key));
    nav();
}
function treeMenu() {
    function branch(n) {
        let kids = direct(n).map(branch).join("");
        if (!visible.includes(n) && !kids) return "";
        return (
            treeRow(n) +
            (kids && (!folded.has(n.key) || filtered())
                ? '<div class="nest ' +
                  (n.kind === "command" ? "guides" : "") +
                  '">' +
                  kids +
                  "</div>"
                : "")
        );
    }
    let rows = T.filter((n) => n.kind === "role")
        .map(branch)
        .join("");
    return rows
        ? '<div class="tocbar"><span>' +
              (filtered()
                  ? visible.length + " 个匹配项"
                  : countKind("role") +
                    " 角色 · " +
                    countKind("command") +
                    " 命令 · " +
                    countKind("guide") +
                    " 指南") +
              '</span><button onclick="foldAll()">' +
              (folded.size
                  ? "全部展开"
                  : "全部收起") +
              "</button></div>" +
              rows
        : "";
}
function skillMenu(skill) {
    if (!visible.length) return "";
    const doc = D.docs[skill.key];
    const chapters = skill.headings.map((pos) => {
        const i = doc.blocks[pos],
            en = D.en[i].replace(/^#+ /, "");
        return (
            "<button class=\"navitem\" onclick=\"go(cur.id,tab,'','b" +
            pos +
            "')\"><span>" +
            esc(D.zh[i] === "译文待更新" ? en : D.zh[i]) +
            '</span><span class="nodeName">' +
            esc(en) +
            "</span></button>"
        );
    });
    return (
        '<div class="category">' +
        esc(skill.group) +
        "</div>" +
        treeRow(skill) +
        '<div class="nest">' +
        chapters.join("") +
        "</div>"
    );
}
function nav(center = false) {
    const tr = tree(cur),
        set = (skillView ? [cur] : tr ? T : N).filter(filter),
        done = set.filter((n) => state.done[n.id]).length;
    document.body.classList.toggle("treeMode", tr || !!skillView);
    for (let [id, b] of [
        ["roles", view === "roles"],
        ["init", view === "skill"],
        ["project", view === "project"],
        ["work", view === "workflow"],
    ]) {
        let el = $("#" + id);
        el.classList.toggle("active", b);
        el.setAttribute("aria-pressed", String(b));
    }
    $("#overview").classList.toggle("selected", cur === overview);
    $("#progress").textContent = done + " / " + set.length;
    $("#bar").style.width = (100 * done) / (set.length || 1) + "%";
    visible = set.filter(match);
    let h = "",
        last = "";
    if (skillView) h = skillMenu(skillView);
    else if (tr) h = treeMenu();
    else
        for (const n of visible) {
            if (n.group !== last) {
                last = n.group;
                h +=
                    '<div class="category">' +
                    esc(last) +
                    "<span>" +
                    visible.filter((v) => v.group === last).length +
                    "</span></div>";
            }
            h +=
                '<button title="' +
                esc(n.id) +
                '" class="navitem ' +
                (cur === n ? "active" : "") +
                '" onclick="go(\'' +
                n.id +
                '\')"><span class="index ' +
                (state.done[n.id] ? "done" : "") +
                '">' +
                (state.done[n.id] ? ic("tick") : navID(n)) +
                "</span><span>" +
                esc(n.title) +
                "<small>" +
                esc(
                    n.type === "command"
                        ? n.op + " · " + n.mode
                        : n.type === "entry"
                          ? "sdd-workflow"
                          : n.id,
                ) +
                "</small></span>" +
                (notes(n.id).length ? '<i class="dot"></i>' : "") +
                "</button>";
        }
    navEl.innerHTML =
        h ||
        '<div class="empty">没有匹配的内容。<br><button class="outlined" onclick="reset()">清除筛选</button></div>';
    if (center) {
        if (cur === overview) navEl.scrollTop = 0;
        const item = $("nav .active");
        if (item) item.scrollIntoView({ block: "nearest" });
    }
    const count = Object.keys(state.notes).length + state.history.length;
    $("#allnotes").innerHTML =
        ic("note") +
        '意见 <span class="count ' +
        (count ? "hot" : "") +
        '">' +
        count +
        "</span>";
}
function clearFilters() {
    statusEl.value = "all";
    qEl.value = "";
    $("#reviewType").value = "all";
    kindEl.value = "all";
}
function reset() {
    clearFilters();
    nav(true);
    pager();
}
function go(id, t, g = "", anchor = "", historyMode = true) {
    if (!Object.hasOwn(by, id)) return;
    const page = pageOf(by[id], t);
    if (page !== view) {
        const target = pages[page];
        const destTab = t ?? (tree(by[id]) ? 0 : 2);
        location.href =
            target + "#" + id + "/" + destTab + "/" + g + "/" + (anchor || "");
        return;
    }
    const n = by[id],
        tr = tree(n);
    if (n === overview && cur !== overview && Number.isInteger(cur.i)) {
        focusIndex = cur.i;
        layoutState = null;
    }

    if (tr !== tree(cur)) {
        navEl.scrollTop = 0;
        clearFilters();
        if (!tr) kindEl.value = "prompt";
    }
    cur = n;
    tab = Number(t ?? (tr ? 0 : 2));
    guide = !tr && keys(cur).includes(g) && g.startsWith("guide.") ? g : "";
    if (tr) {
        if (n !== skill) lastTree = id;
        else tab = 0;
        let a = n.kind === "command" ? parentOf(n) : n;
        while (a) {
            folded.delete(a.key);
            a = parentOf(a);
        }
        if (!(tab === 0 || tab === 6 || (tab > 0 && tab <= fields(cur).length)))
            tab = 0;
    } else {
        lastFlow = id;
        if (tab < 0 || tab > 4) tab = 2;
    }
    output = isOutput(n, tab)
        ? n.outputs?.find((o) => templatePart(o) === anchor) || n.outputs?.[0]
        : undefined;
    showSource = false;
    if (n !== overview && !match(n)) clearFilters();
    document.body.classList.remove("open");
    document.body.classList.toggle("mapMode", n === overview);
    nav(true);
    render();
    window.scrollTo(0, 0);
    const hash =
        "#" +
        id +
        "/" +
        tab +
        "/" +
        guide +
        ((skillView || output) && anchor ? "/" + anchor : "");
    if (historyMode && location.hash !== hash)
        history.pushState(null, "", hash);
    if (anchor && !output) {
        const el = document.getElementById("p" + anchor);
        if (el) {
            el.scrollIntoView({ block: "center" });
            el.classList.add("flash");
            setTimeout(() => el.classList.remove("flash"), 1800);
        }
    }
}
function readHash() {
    let [id, t, g, a] = location.hash.slice(1).split("/");
    if (id.startsWith("tree-") && !Object.hasOwn(by, id)) {
        const target = runtimeLinks[id.slice(5)];
        if (target) id = "tree-" + target;
    }
    go(
        Object.hasOwn(by, id)
            ? id
            : (skillView?.id ?? (view === "roles" ? T[0].id : "overview")),
        /^[0-6]$/.test(t) ? +t : undefined,
        g,
        a || "",
        false,
    );
}
window.onpopstate = readHash;
function neighbor(d) {
    if (skillView) return;
    if (visible.includes(cur)) return visible[visible.indexOf(cur) + d];
    let set = tree(cur) ? T : N;
    return (d > 0 ? visible : [...visible].reverse()).find(
        (n) => (set.indexOf(n) - set.indexOf(cur)) * d > 0,
    );
}
function advance(d) {
    const n = neighbor(d);
    if (n) go(n.id);
}
function pager() {
    document
        .querySelectorAll("[data-dir]")
        .forEach((b) => (b.disabled = !neighbor(Number(b.dataset.dir))));
}
function mark() {
    const id = cur.id;
    if (state.done[id]) delete state.done[id];
    else state.done[id] = true;
    save();
    nav();
    render();
    toast(state.done[id] ? "已标记为已评审" : "已取消评审标记");
}

function link(id, t = 2) {
    let n = by[id];
    return n
        ? '<button title="' +
              esc(n.title) +
              '" onclick="go(\'' +
              id +
              "'," +
              t +
              ')">' +
              esc(id) +
              " ↗</button>"
        : esc(id);
}
const linkset = (ids) =>
    '<div class="links">' + ids.map((id) => link(id)).join("") + "</div>";
function panel(title, h) {
    return '<section class="panel"><h3>' + title + "</h3>" + h + "</section>";
}
const pre = (x) =>
        "<pre>" + esc(typeof x === "string" ? x : json(x)) + "</pre>",
    tagList = (a) =>
        '<div class="flex wrap">' +
        a.map((x) => "<code>" + esc(x) + "</code>").join(" ") +
        "</div>";
function text(s) {
    if (s.startsWith("|"))
        return (
            "<table>" +
            s
                .split("\n")
                .filter((_, i) => i !== 1)
                .map(
                    (row, i) =>
                        "<tr>" +
                        row
                            .split("|")
                            .slice(1, -1)
                            .map(
                                (c) =>
                                    "<td>" +
                                    esc(c.replaceAll(chr, "").trim()) +
                                    "</td>",
                            )
                            .join("") +
                        "</tr>",
                )
                .join("") +
            "</table>"
        );
    if (s.startsWith(chr.repeat(3)))
        return "<code>" + esc(s.slice(3, -3).replace(/^text /, "")) + "</code>";
    return esc(s.replace(/^#+ /, "").replace(/^- /, ""))
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
}
const chr = String.fromCharCode(96);
let rows = {};
function noteButton(p) {
    const note = state.notes[key(p)];
    return (
        '<button aria-label="' +
        (note ? "编辑意见" : "添加意见") +
        '" title="' +
        (note ? "编辑意见" : "添加意见") +
        '" class="note ' +
        (note ? "has" : "") +
        '" onclick="edit(\'' +
        p +
        "')\">" +
        ic(note ? "note" : "add") +
        "</button>"
    );
}
function pair(p, z, e, cls = "") {
    if (z === "译文待更新") cls += " pending";
    rows[p] = { zh: z, en: e };
    let a = state.notes[key(p)];
    return (
        '<div id="p' +
        p +
        '" class="pair ' +
        cls +
        (a ? " annotated" : "") +
        '"><div class="cn">' +
        text(z) +
        '</div><div class="en" lang="en">' +
        text(e) +
        "</div>" +
        noteButton(p) +
        (a
            ? '<button class="snippet" onclick="edit(\'' +
              p +
              "')\"><b>" +
              esc(a.kind) +
              "</b>" +
              esc(a.body) +
              "</button>"
            : "") +
        "</div>"
    );
}
function board(h) {
    return (
        '<div class="board ' +
        (lang === "both" ? "" : "solo " + lang) +
        '"><div class="pair label"><div class="cn">中文译文</div><div class="en">ENGLISH · 原文</div><span>意见</span></div>' +
        h +
        "</div>"
    );
}
function docview(k) {
    return board(
        D.docs[k].blocks
            .map((i, j) =>
                pair(
                    "b" + j,
                    D.zh[i],
                    D.en[i],
                    D.en[i].startsWith("#") ? "section" : "",
                ),
            )
            .join(""),
    );
}
function options(n) {
    const raw = n.raw.options;
    if (Array.isArray(raw)) return raw;
    const arrays = String(raw).match(/\[[^\[\]]*\]/g) || [];
    try {
        return arrays.length
            ? [
                  ...new Set(
                      arrays.reverse().flatMap((value) => JSON.parse(value)),
                  ),
              ]
            : [String(raw)];
    } catch {
        return [String(raw)];
    }
}
const optionZH = {
    confirm: "确认",
    defer: "推迟",
    reject: "拒绝",
    "provide-matching-baseline": "提供匹配的基线",
    "pause-affected": "暂停受影响部分",
    "direct-feedback": "直接反馈",
    "approve-governance": "批准治理变更",
    "revise-spec": "修订规格",
    "confirm-plan": "确认计划",
    cancel: "取消",
    "confirm-prototype": "确认原型",
    "approve-and-build": "批准并开发（仅非 design 意图）",
    "revise-prototype": "修改原型",
    "return-to-requirements": "返回需求",
    abandon: "放弃",
    "confirm-spec": "确认规格",
    "authorize-delivery": "授权交付",
    "select-partial-scope": "选择部分范围",
    "defer-delivery": "推迟交付",
    "authorize-selected-scope": "授权选定范围",
    approve: "批准",
    "pass-batch": "本批通过",
    "report-deviations": "报告偏差",
    "confirm-and-signoff": "确认并签收",
    pause: "暂停",
    "approve-all": "全部批准",
    "approve-partial": "部分批准",
    retriage: "重新分诊",
    "authorize-expanded-scope": "授权扩大范围",
    "return-to-upstream": "返回上游",
    "signoff-release": "发布签收",
    "signoff-batch": "批次签收",
    "signoff-item": "单项签收",
};
function params(items) {
    return (
        '<div class="params">' +
        items
            .map(
                ([k, v]) =>
                    "<div>" +
                    esc(v) +
                    '<span class="mono">' +
                    esc(k) +
                    "</span></div>",
            )
            .join("") +
        "</div>"
    );
}
function body() {
    const n = cur,
        r = n.raw,
        key = docKey(),
        cmd = n.type === "command",
        gate = n.type === "gate",
        ent = n.type === "entry",
        val = n.type === "validate";
    if (key) return docview(key);
    if (tab === 0) {
        let h = panel(
            "输入参数",
            (n.params ? params(n.params) : "") +
                pre(
                    ent
                        ? r
                        : cmd
                          ? r.input?.args || r.input
                          : gate
                            ? r.message
                            : r.inputs || r.condition || r.expression || r,
                ),
        );
        if (r.binding) h += panel("范围与授权绑定", pre(r.binding));
        if (n.read) h += panel("模式允许读取的资产", tagList(n.read));
        if (n.refs.length) h += panel("直接引用的步骤", linkset(n.refs));

        return h;
    }
    if (tab === 1)
        return panel(
            n.role,
            ent
                ? "Harness 负责调用技能、处理权限和用户交互。入口协议见 Command。"
                : gate
                  ? "Harness 将问题交给用户。此处没有模型角色提示词。"
                  : "工作流引擎执行此步骤，没有独立的角色提示词。",
        );
    if (tab === 2) {
        if (gate)
            return (
                board(
                    pair("message", n.zh, r.message) +
                        pair("choices", "可用操作", "Options", "section") +
                        options(n)
                            .map((x, i) =>
                                pair(
                                    "option" + i,
                                    optionZH[x] || "译文待更新",
                                    x,
                                ),
                            )
                            .join(""),
                ) +
                '<p class="rule">双花括号内为运行时表达式。仅由变量提供的问题按来源说明，具体内容随请求变化。</p>'
            );
        return (
            panel(
                val
                    ? "引擎检查 · " + esc(r.check)
                    : "流程控制 · " + esc(n.type),
                "<p>此步骤由引擎执行，没有自然语言提示词。</p>" + pre(r),
            ) + children(n)
        );
    }
    if (tab === 3) {
        let h = panel(
            "交付物或结果",
            esc(n.out) +
                (r.outcomes
                    ? '<p class="dim">本次调用声明的结果码</p>' +
                      params(r.outcomes.map((k) => [k, D.od[k] || k]))
                    : "") +
                (gate ? pre(r.options) : ""),
        );
        if (n.write)
            h += panel(
                "模式允许写入的资产",
                n.write.length ? tagList(n.write) : "只读",
            );
        if (r.persist) h += panel("引擎持久化动作", pre(r.persist));
        h += panel(
            "直接引用本节点的步骤",
            n.cons.length
                ? linkset(n.cons)
                : "未发现显式步骤引用。持久化交付物也可能由其他步骤按路径读取。",
        );
        return h + children(n);
    }
    let h = "";
    if (cmd)
        h += panel(
            "交接检查",
            "引擎核对角色、模式及声明的结果码。" +
                (r.require_evidence ? "需要证据。" : "此节点未显式要求证据。") +
                (r.evidence_optional_for
                    ? "<p>以下结果可不附证据</p>" +
                      tagList(r.evidence_optional_for)
                    : "") +
                '<p class="source">src/sdd_workflow/workflows/handoff.py</p>',
        );
    if (
        n.links.includes("validate-task-review") ||
        n.links.includes("validate-prereq-review")
    )
        h += panel(
            "任务校验结果",
            "VALID 允许继续分配任务。PLANNING_FIX_REQUIRED 表示需要修正计划，STALE_REVIEW 表示评审快照已过期。具体流转以所在分支条件为准。",
        );
    if (n.links.length)
        h +=
            '<p class="rule">关联的检查及计算按分支执行。点开步骤查看输入、引用和路由条件。</p>' +
            n.links
                .map((id) => {
                    const v = by[id];
                    return panel(
                        esc(v.title),
                        link(id) +
                            " <code>" +
                            esc(v.raw.check) +
                            '</code> <span class="dim">L' +
                            v.line +
                            "</span>" +
                            (v.cons.length
                                ? '<p class="dim">结果引用</p>' +
                                  linkset(v.cons)
                                : ""),
                    );
                })
                .join("");
    if (val)
        h += panel(
            esc(n.title),
            '<div class="source">src/sdd_workflow/workflows/step/validate/__init__.py' +
                (n.py ? " · L" + n.py : " · 未找到检查实现") +
                "</div>" +
                pre(r) +
                "<p>结果引用</p>" +
                linkset(n.cons),
        );
    else if (gate)
        h += panel(
            "决策响应约束",
            pre(
                Object.fromEntries(
                    Object.entries(r).filter(([k]) =>
                        [
                            "options",
                            "strict_choice",
                            "allow_text",
                            "on_reject",
                            "record_decisions",
                        ].includes(k),
                    ),
                ),
            ) + "决策由用户作出。未单列独立产物检查。",
        );
    else if (ent)
        h += panel(
            "入口与恢复",
            "入口协议由 Harness 遵循。引擎读取工作流定义，按步骤校验请求和响应。首项检查为 " +
                link(N[1]?.id),
        );
    else if (!cmd) h += panel("控制条件", pre(r) + children(n));
    else if (!n.links.length)
        h += panel(
            "专项检查",
            "本次调用未单列专项关联检查。请结合 Output 的引用和 Command 约定核对具体路径。",
        );
    return (
        h +
        '<p class="source">工作流检查入口 · src/sdd_workflow/workflows/step/validate/__init__.py<br>此页展示检查关系，执行结果请以实际运行记录为准。</p>'
    );
}
function children(n) {
    const ids = N.filter((v) => v.parents.at(-1) === n.id).map((v) => v.id);
    return ids.length ? panel("包含的步骤", linkset(ids)) : "";
}

function treeLink(k, caption) {
    const n = treeBy[k];
    return n
        ? '<button class="inlineRef" onclick="go(\'' +
              n.id +
              "')\">" +
              esc(caption || n.title) +
              " " +
              ic("jump") +
              "</button>"
        : "";
}
function goButton(n, caption) {
    return (
        '<button class="inlineRef" onclick="go(\'' +
        n.id +
        "')\">" +
        esc(caption || n.title) +
        " " +
        ic("jump") +
        "</button>"
    );
}
function controls(n) {
    return (
        '<div class="controls"><button class="outlined sm" data-dir="-1" aria-label="上一项" onclick="advance(-1)">' +
        ic("prev") +
        '</button><button class="outlined sm" data-dir="1" aria-label="下一项" onclick="advance(1)">' +
        ic("next") +
        '</button><button class="' +
        (state.done[n.id] ? "selected" : "outlined") +
        '" onclick="mark()">' +
        ic("tick") +
        (state.done[n.id] ? "已评审" : "标为已评审") +
        "</button></div>"
    );
}
function toolBar(hasText = true) {
    let k = docKey(),
        src = sources(),
        n = cur;
    const sourceLabel = tree(n) || !k ? src + " · L" + n.line : src;
    const picker = hasText
        ? '<select aria-label="语言" onchange="chooseLanguage(this.value)">' +
          ["中英对照", "仅中文", "English"]
              .map(
                  (v, i) =>
                      '<option value="' +
                      ["both", "zh", "eng"][i] +
                      '" ' +
                      (["both", "zh", "eng"][i] === lang ? "selected" : "") +
                      ">" +
                      v +
                      "</option>",
              )
              .join("") +
          "</select>"
        : "";
    let h =
        '<div class="toolbar"><div class="flex"><span class="source mono">' +
        esc(sourceLabel) +
        '</span><button title="查看原文与配置" onclick="showRaw()">' +
        ic("source") +
        "源码" +
        '</button></div><div class="flex">' +
        picker +
        '<button class="outlined" onclick="edit(\'whole\')">' +
        ic("add") +
        (tree(n) && tab > 0 ? "此项意见" : "本页意见") +
        "</button></div></div>";
    rows.whole = {
        en:
            (skillView?.name || n.name || n.id) +
            " / " +
            field() +
            " / " +
            (k || ""),
        zh: n.title + " · " + field(),
    };
    let note = state.notes[key("whole")];
    if (note)
        h +=
            '<div class="rule" style="white-space:pre-wrap;overflow-wrap:anywhere"><button onclick="edit(\'whole\')">编辑意见</button>' +
            esc(note.body) +
            "</div>";
    return h;
}
function showRaw() {
    const d = D.docs[docKey()];
    if (cur === overview) return mapSource();
    if (skillView || tree(cur))
        return modal(
            skillView
                ? skillView.title + " · SKILL.md"
                : "专业提示词源码",
            "<b>" +
                esc(d.path) +
                (view === "project" ? " · 渲染原文" : "") +
                "</b>" +
                pre(d.raw),
        );
    modal(
        "原文与节点配置",
        (d ? "<b>" + esc(d.path) + " · 渲染原文</b>" + pre(d.raw) : "") +
            "<b>workflow.yml · L" +
            cur.line +
            " · 节点配置</b>" +
            pre(cur.raw) +
            '<p class="dim">按解析后的字段展示。各子步骤单独列出。</p>',
    );
}
function calls(n) {
    if (!n.runtime)
        return panel(
            "未独立注册",
            "此处评审专业提示词和交付物。当前注册表没有对应的独立运行时绑定。",
        );
    const sites = n.calls.map((id) => by[id]);
    return (
        '<p class="rubric">' +
        esc(n.runtime + (n.actor ? " · " + n.actor : "")) + "　" +
        (n.kind === "guide"
            ? "列出可能加载该指南的步骤，具体取决于分配的任务类型。"
            : "下列位置使用已安装的运行时提示词。分支条件决定实际调用。") +
        '点击步骤查看当前输入、绑定、输出和验证。</p><div class="callList">' +
        sites
            .map(
                (x) =>
                    '<section class="call"><div class="edge wrap"><span class="flex wrap">' +
                    goButton(x) +
                    '<span class="tag">' +
                    esc(x.mode) +
                    '</span></span><span class="mono dim">' +
                    esc(x.id) +
                    " · L" +
                    x.line +
                    '</span></div><p><span class="cap">输入</span>' +
                    esc(
                        x.params
                            ?.map((y) => y[1])
                            .filter((t) => t !== "模式")
                            .join(" · ") || "见步骤绑定",
                    ) +
                    '</p><p><span class="cap">输出</span>' +
                    esc(x.out) +
                    '</p><div class="links"><span class="cap">检查</span>' +
                    (x.links.length
                        ? x.links.map((id) => link(id)).join("")
                        : "<small>查看该步骤的交接条件和后续分支</small>") +
                    "</div></section>",
            )
            .join("") +
        "</div>"
    );
}
function renderSkill(skill) {
    const doc = D.docs[skill.key];
    const pairs = doc.blocks.map((i, j) =>
        pair(
            "b" + j,
            D.zh[i],
            D.en[i],
            D.en[i].startsWith("#") ? "section" : "",
        ),
    );
    const head =
        '<div class="headrow"><div><div class="crumb"><b>' +
        esc(skill.title) +
        "</b><i></i>" +
        (view === "project"
            ? "<button onclick=\"go('entry',0)\">工作流入口 " +
              ic("jump") +
              "</button>"
            : "项目初始化") +
        "</div><h1>" +
        esc(skill.name) +
        charCount(skill) +
        "</h1>" +
        (view === "project"
            ? '<div class="subtitle mono">.agents/skills/sdd-workflow/SKILL.md</div>'
            : "") +
        "</div>" +
        controls(skill) +
        "</div>";
    const intro = skill.intro
        ? "<h2>技能说明与运行条件</h2>" +
          board(pairs.slice(0, skill.intro).join(""))
        : "";
    return (
        head +
        toolBar() +
        intro +
        "<h2>提示词正文</h2>" +
        board(pairs.slice(skill.intro).join(""))
    );
}
const outputKinds = {
    primary: "主交付物",
    conditional: "按需交付",
    attachment: "可选附件",
    guide: "指南模板",
};
function selectOutput(index) {
    const item = cur.outputs[index];
    if (item === output) return;
    go(cur.id, tab, "", templatePart(item));
    $(".outputFiles [aria-pressed=true]").focus({ preventScroll: true });
}
function selectSource(source) {
    showSource = source;
    render();
    $(".outputMode [aria-pressed=true]").focus({ preventScroll: true });
}
function expandTemplate(open) {
    for (const d of document.querySelectorAll(".tpl-tree details"))
        d.open = open;
}
function outputNote(part, caption) {
    const note = state.notes[key(part)];
    if (!note) return "";
    return `<button class="outputNote" data-part="${esc(part)}" onclick="edit(this.dataset.part)"><b>${caption} · ${esc(note.kind)}</b><span>${esc(note.body)}</span></button>`;
}
function renderOutputs(n) {
    rows.whole = {
        zh: n.title + " · Output",
        en: n.name + " / Output / " + n.key,
    };
    if (!output) {
        return (
            toolBar(false) +
            '<p class="rule">此命令未关联独立模板。请在正文中核对返回结果和交付要求。</p>'
        );
    }
    const { file, title, description, owner } = output;
    const { raw, format, path, digest } = D.templates[file];
    const part = templatePart(output);
    rows[part] = {
        zh: title + " · " + description,
        en: path + " · " + owner,
        doc: file,
        source: path,
        line: 1,
        digest,
    };
    const files = n.outputs
        .map((o, i) => {
            const dot = state.notes[key(templatePart(o))]
                ? '<i class="dot"></i>'
                : "";
            return `<button aria-pressed="${o === output}" onclick="selectOutput(${i})">
            ${esc(o.title)}<small>${esc(outputKinds[o.kind])}</small>${dot}</button>`;
        })
        .join("");
    const content = showSource
        ? renderTemplateSource(raw, format, file)
        : renderTemplateContent(raw, format, file);
    const treeTools =
        !showSource &&
        ["json", "xml"].includes(format) &&
        content.includes("<details")
            ? `<div class="outputExpand flex">
            <button onclick="expandTemplate(true)">全部展开</button>
            <button onclick="expandTemplate(false)">全部折叠</button></div>`
            : "";
    const hasNote = state.notes[key(part)];
    return `<section class="outputView" aria-label="输出模板">
        <div class="outputPicker edge wrap">
            <div class="outputFiles flex wrap" role="group" aria-label="选择交付物">${files}</div>
            <button class="overallNote" onclick="edit('whole')">${ic("note")}整体意见</button>
        </div>
        ${outputNote("whole", "整体意见")}
        <p class="outputDescription"><b>模板归属 · ${esc(owner)}</b> ${esc(description)}</p>
        <div class="outputFrame">
            <div class="outputBar edge wrap">
                <div class="flex wrap">
                    <span class="source mono">${esc(path)}</span>${treeTools}
                </div>
                <div class="outputActions flex wrap">
                    <div class="outputMode" role="group" aria-label="模板展示方式">
                        <button aria-pressed="${!showSource}" onclick="selectSource(false)">预览</button>
                        <button aria-pressed="${showSource}" onclick="selectSource(true)">${ic("source")}源码</button>
                    </div>
                    <button class="outlined" onclick="edit(templatePart(output))">
                        ${ic(hasNote ? "note" : "add")}${hasNote ? "编辑模板意见" : "模板意见"}
                    </button>
                </div>
            </div>
            ${outputNote(part, "模板意见")}
            <div class="outputBody">${content}</div>
        </div>
    </section>`;
}
function renderTree() {
    const n = cur,
        p = parentOf(n),
        kids = direct(n),
        isRole = n.kind === "role",
        lbl = fields(n);
    let crumb =
        "<b>Role → Command</b><i></i>" +
        (p
            ? "<button onclick=\"go('" +
              p.id +
              "')\">" +
              esc(p.title) +
              "</button><i></i>"
            : "") +
        shortNames[n.kind];
    let h =
        '<div class="headrow"><div><div class="crumb">' +
        crumb +
        "</div><h1>" +
        esc(n.title) +
        '<span class="hEnglish">' +
        esc(n.name) +
        "</span></h1></div>" +
        controls(n) +
        "</div>";
    const refs = isRole
        ? kids.map((x) => treeLink(x.key)).join("")
        : treeLink(n.role, "上位" + shortNames[p.kind] + " · " + p.title);
    const actor = n.actor && n.actor !== n.owner ? " · 运行时归 " + n.actor : "";
    const binding = n.runtime
        ? (n.kind === "guide" ? "同名运行时指南" : "同名运行时绑定") + actor
        : "未独立注册";
    h +=
        (!D.runtimeLinks ? '<div class="scopeNote">当前服务仍在提供旧版评审树。重启本地评审服务后刷新，即可查看独立专业提示词。</div>' : "") +
        '<div class="titleMeta"><span class="liveTag">' +
        (D.runtimeLinks ? "专业提示词" : "旧版评审树") + "</span>" +
        '<small>' + (D.runtimeLinks ? esc(binding) : "") + "</small>" + refs +
        (!isRole && kids.length
            ? '<button class="inlineRef" onclick="showGuides()">指南 · ' +
              kids.length + " " + ic("next") + "</button>"
            : "") +
        "</div>";
    const activeNote = (i) =>
        notes().some(
            (x) =>
                x.tab === i ||
                (i > 0 &&
                    i !== 6 &&
                    !isOutput(n, i) &&
                    /^b/.test(x.part) &&
                    n.lens[i - 1]?.includes(
                        D.docs[n.key].blocks[+x.part.slice(1)],
                    )),
        );
    const tabBtn = (s, i) =>
        '<button class="' +
        (tab === i ? "active " : "") +
        (i === 6 ? "last" : "") +
        '" onclick="go(cur.id,' +
        i +
        ')">' +
        s +
        (activeNote(i) ? '<i class="dot"></i>' : "") +
        "</button>";
    h +=
        '<div class="lenses">' +
        tabBtn("正文", 0) +
        lbl.map((s, i) => tabBtn(s, i + 1)).join("") +
        tabBtn(
            '运行时绑定 <span class="count">' + n.calls.length + "</span>",
            6,
        ) +
        "</div>";
    if (isOutput(n, tab)) {
        if (n.kind === "command") {
            const doc = D.docs[n.key];
            const paragraphs = doc.blocks.map((id, i) =>
                n.lens[tab - 1].includes(id) ? pair("b" + i, D.zh[id], D.en[id]) : "",
            );
            h += board(paragraphs.join(""));
        }
        return h + renderOutputs(n);
    }
    if (tab > 0 && tab < 6) {
        h +=
            '<div class="lensHint"><b>' +
            lbl[tab - 1] +
            "</b>" +
            esc((isRole ? roleAsk : cmdAsk)[tab - 1]) +
            "</div>";
    }
    h += toolBar(tab !== 6);
    if (tab === 6) h += calls(n);
    else {
        const indexes = tab ? n.lens[tab - 1] : null;
        h += board(
            D.docs[n.key].blocks
                .map((i, j) =>
                    !indexes || indexes.includes(i)
                        ? pair(
                              "b" + j,
                              D.zh[i],
                              D.en[i],
                              D.en[i].startsWith("#") ? "section" : "",
                          )
                        : "",
                )
                .join(""),
        );
        if (kids.length)
            h +=
                '<div class="titleMeta"><small>' +
                (isRole ? "继续评审下属命令" : "按需指南") +
                "</small>" +
                kids.map((x) => treeLink(x.key)).join("") +
                "</div>";
    }
    return h;
}
function showGuides() {
    modal(
        "按需指南",
        direct(cur)
            .map(
                (n) =>
                    '<div class="item"><button class="outlined" onclick="dlg.close();go(\'' +
                    n.id +
                    "')\">" +
                    esc(n.title) +
                    " · " +
                    esc(n.name) +
                    ic("jump") +
                    "</button></div>",
            )
            .join(""),
    );
}

const flowKinds = {
    entry: "入口",
    gate: "人工决策",
    command: "命令",
    validate: "引擎检查",
    if: "条件分支",
    switch: "结果路由",
    while: "前测循环",
    "do-while": "后测循环",
};
const terminalNames = { end: "结束", abort: "中止", fail: "失败" };
const symbol = (n) =>
    ["if", "switch"].includes(n.type)
        ? "route"
        : n.type.endsWith("while")
          ? "cycle"
          : n.type;
const num = (i) => String(i).padStart(3, "0"),
    nid = (i) => "N" + num(i);
const stageNames = [...new Set(N.map((n) => n.group))];
const stepTag = (n) =>
    '<i class="sym v-' + symbol(n) + '"></i>' + flowKinds[n.type];
let focusIndex = 0,
    zoomLevel = 1,
    chartPoints = [],
    layoutState = null,
    measuring;
function mapSource() {
    modal(
        "Mermaid · 全路径源码",
        '<div class="edge"><small>入口 + ' +
            (N.length - 1) +
            " 个 YAML 步骤 · " +
            N.reduce((s, n) => s + n.edges.length, 0) +
            ' 条控制流连线</small><button class="primary" onclick="downloadGraph()">下载 .mmd</button></div><pre id="mapSource">' +
            esc(D.mmd) +
            "</pre>",
    );
}
function downloadGraph() {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
        new Blob([D.mmd], { type: "text/plain;charset=utf-8" }),
    );
    a.download = "sdd-workflow-" + D.meta + ".mmd";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
function renderMap() {
    rows.whole = { en: "Workflow overview", zh: "全路径与节点表" };
    let h =
        '<div class="mapHead"><div><h1>工作流全路径 <span class="tag green">v' +
        esc(D.version) +
        "</span></h1><p>入口 + " +
        (N.length - 1) +
        " 个步骤 · " +
        countSteps("command") +
        " 次命令调用 · " +
        countSteps("gate") +
        " 个人工决策 · " +
        countSteps("validate") +
        " 项引擎检查 · " +
        N.filter((n) => !types[n.type]).length +
        ' 个控制节点</p></div><div class="flex"><button class="outlined" onclick="mapSource()">' +
        ic("source") +
        'Mermaid 源码</button><button class="outlined" onclick="location.href=pages.project">入口提示词</button><button class="outlined ' +
        (state.notes[key("whole")] ? "has" : "") +
        '" onclick="edit(\'whole\')">' +
        ic("note") +
        "全图意见</button></div></div>";
    h +=
        '<section id="graphFrame" class="canvas"><div class="mapTools"><div class="flex"><select id="jumpStage" aria-label="跳转到流程阶段" onchange="focusChart(+this.value,true)">' +
        stageNames
            .map(
                (g, i) =>
                    '<option value="' +
                    N.find((n) => n.group === g).i +
                    '">' +
                    pad(i) +
                    "　" +
                    esc(g) +
                    "</option>",
            )
            .join("") +
        '</select></div><div class="legend">' +
        [
            ["command", "命令"],
            ["gate", "决策"],
            ["validate", "检查"],
            ["route", "分支"],
            ["cycle", "循环"],
            ["failed", "失败 / 中止"],
        ]
            .map(([t, l]) => '<span class="v-' + t + '">' + l + "</span>")
            .join("") +
        '</div><div class="flex"><button class="zoom outlined" aria-label="缩小" onclick="zoomTo(zoomLevel/1.25)">−</button><span class="pct" id="zoomVal">100%</span><button class="zoom outlined" aria-label="放大" onclick="zoomTo(zoomLevel*1.25)">+</button><button onclick="fitChart(false)">适宽</button><button onclick="fitChart(true)">全图</button><button onclick="focusChart(focusIndex,true,true)">定位</button><button class="outlined" id="full" onclick="toggleCanvas()">全屏</button></div></div>';
    h +=
        '<div id="canvasBox"><div id="chartPane" tabindex="0" aria-label="全路径图，可拖动、滚动或点击节点"><div id="sizer"></div></div><div id="miniBox" title="点击缩略图定位" aria-label="路径缩略图"><div id="miniBand"></div></div></div><div id="peek"></div></section>';
    h +=
        '<div id="rowTools"><div class="flex"><span class="mapTitle">节点表</span><span id="rowCount"></span></div><div class="flex"><label class="search">' +
        ic("search") +
        '<input id="findStep" placeholder="搜索编号、节点或命令" type="search"></label><select id="stepType" aria-label="类型筛选"><option value="">全部类型</option>' +
        Object.entries(flowKinds)
            .map(([k, v]) => '<option value="' + k + '">' + v + "</option>")
            .join("") +
        '</select><select id="tableStatus" aria-label="表格评审状态"><option value="">全部状态</option><option value="pending">待评审</option><option value="done">已评审</option><option value="note">有意见</option></select><button class="outlined" onclick="resetTable()">重置</button></div></div>';
    h +=
        '<div id="nodeLedger"><table aria-label="工作流节点表"><colgroup>' +
        [6, 20, 14, 16, 17, 18, 9]
            .map((w) => '<col style="width:' + w + '%">')
            .join("") +
        '</colgroup><thead><tr><th>图号</th><th>节点 / Step ID</th><th>角色 · 操作</th><th>输入 / 判断依据</th><th>产物 / 验证</th><th>分支 → 目标</th><th>评审</th></tr></thead><tbody id="flowRows"></tbody></table></div>';
    h +=
        '<div class="mapFoot">拖动平移，Ctrl + 滚轮缩放。单击节点联动表格，双击打开详情。图号按 YAML 定义顺序分配，实际顺序由连线和分支条件决定。后测循环先执行循环体，再进入编号对应的判断。红色标记表示该分支就地终止。引擎通用异常、暂停和恢复沿用原步骤，不单独画为业务节点。<br>图中只包含当前工作流绑定。' +
        treeLink("analyzer", "查看 Analyzer 专业提示词") +
        "</div>";
    return h;
}
function linkIndex(i, caption = "", detail = "") {
    if (typeof i !== "number")
        return (
            '<span class="endLabel">' +
            esc(caption ? caption + " → " : "") +
            terminalNames[i] +
            "</span>"
        );
    return (
        '<button class="road" title="' +
        esc((detail ? detail + " → " : "") + N[i].title + " · " + N[i].id) +
        '" onclick="event.stopPropagation();focusChart(' +
        i +
        ',true)">' +
        esc(caption) +
        " <b>" +
        num(i) +
        "</b></button>"
    );
}
function rowContent(n) {
    const r = n.raw,
        t = n.type,
        v = t === "validate",
        cmd = t === "command",
        gate = t === "gate",
        control = !isPrompt(n) && !v;
    let input = n.params?.map((v) => v[1]).join("、") || "";
    if (v) input = Object.keys(r.inputs || {}).join(" · ") || "项目上下文";
    if (t === "entry") input = "goal · delivery_intent";
    if (gate) input = n.zh.replace(/\{\{[\s\S]*?\}\}/g, "〔上下文〕");
    if (control)
        input =
            (n.refs.length
                ? "引用 " + n.refs.map((id) => num(by[id].i)).join("、")
                : "流程输入") +
            (r.max_iterations ? " · 最多 " + r.max_iterations + " 轮" : "");
    const out = v
        ? n.title
        : control
          ? r.expression
              ? "匹配结果码"
              : t.endsWith("while")
                ? "继续、退出或停止"
                : "选择条件路径"
          : n.out;
    const title = v ? n.label : n.title;
    const next = n.edges.map((e) => linkIndex(...e)).join("");
    const hasNote = notes(n.id).length > 0,
        done = state.done[n.id];
    return (
        '<tr id="step' +
        n.i +
        '" onclick="focusChart(' +
        n.i +
        ',true)" class="' +
        (focusIndex === n.i ? "active" : "") +
        '"><td><button class="rowId" title="在图上定位">' +
        num(n.i) +
        '</button></td><td><button class="rowTitle" onclick="event.stopPropagation();go(\'' +
        n.id +
        '\')" title="查看节点与提示词">' +
        esc(title) +
        ' ↗</button><span class="mono">' +
        esc(n.id) +
        " · L" +
        n.line +
        "</span></td><td>" +
        stepTag(n) +
        (cmd
            ? '<span class="mono">' +
              esc(n.role) +
              "<br>" +
              esc(n.op) +
              " / " +
              esc(n.mode) +
              "</span>"
            : v
              ? '<span class="mono">' + esc(r.check) + "</span>"
              : "") +
        '</td><td title="' +
        esc(r.condition || r.expression || input) +
        '"><span class="trunc">' +
        esc(input) +
        "</span></td><td>" +
        esc(out) +
        (cmd && n.links.length
            ? '<span class="mono">检查 ' +
              n.links.map((id) => num(by[id].i)).join(" · ") +
              "</span>"
            : "") +
        '</td><td><div class="nextSteps">' +
        next +
        "</div>" +
        (r.expression
            ? '<details onclick="event.stopPropagation()"><summary>分支码</summary>' +
              n.edges
                  .map(([to, cap, detail]) =>
                      detail
                          ? '<span class="mono">' +
                            esc(detail) +
                            " → " +
                            num(to) +
                            "</span>"
                          : "",
                  )
                  .join("") +
              "</details>"
            : "") +
        '</td><td><div class="actions"><button onclick="event.stopPropagation();annotateStep(' +
        n.i +
        ')" title="添加节点意见" class="outlined ' +
        (hasNote ? "has" : "") +
        '">' +
        ic(hasNote ? "note" : "add") +
        (hasNote ? notes(n.id).length : "") +
        '</button><button onclick="event.stopPropagation();toggleDone(' +
        n.i +
        ')" class="outlined ' +
        (done ? "on" : "") +
        '" aria-label="' +
        (done ? "撤销评审" : "标为已评审") +
        '">' +
        ic("tick") +
        "</button></div></td></tr>"
    );
}
function annotateStep(i) {
    go(N[i].id);
    edit("whole");
}
function toggleDone(i) {
    const id = N[i].id;
    if (state.done[id]) delete state.done[id];
    else state.done[id] = true;
    save();
    updateRows();
    nav();
    toast(state.done[id] ? "已评审 " + id : "已取消评审标记");
}
function resetTable() {
    for (let k of ["#stepType", "#tableStatus", "#findStep"]) $(k).value = "";
    updateRows();
}
function updateRows() {
    const q = $("#findStep").value.trim().toLowerCase(),
        type = $("#stepType").value,
        st = $("#tableStatus").value;
    const shown = N.filter(
        (n) =>
            (!type || n.type === type) &&
            (!st ||
                (st === "note"
                    ? notes(n.id).length
                    : st === "done"
                      ? state.done[n.id]
                      : !state.done[n.id])) &&
            (!q ||
                [
                    num(n.i),
                    n.id,
                    n.title,
                    n.group,
                    n.raw.check,
                    n.role,
                    roles[n.role],
                    n.mode,
                    n.op,
                    n.label,
                    n.out,
                ]
                    .join(" ")
                    .toLowerCase()
                    .includes(q)),
    );
    $("#flowRows").innerHTML =
        shown.map(rowContent).join("") ||
        '<tr><td colspan="7">没有匹配的节点，请调整筛选条件。</td></tr>';
    $("#rowCount").textContent =
        shown.length +
        " / " +
        N.length +
        " 项 · 已评审 " +
        N.filter((n) => state.done[n.id]).length;
}
function seeRow(i) {
    if (!$("#step" + i)) resetTable();
    const pane = $("#nodeLedger"),
        row = $("#step" + i);
    $("#nodeLedger tr.active")?.classList.remove("active");
    row.classList.add("active");
    pane.scrollTop +=
        row.getBoundingClientRect().top -
        pane.getBoundingClientRect().top -
        pane.querySelector("thead").clientHeight -
        3;
}
function locateStep(i) {
    if (!$("#step" + i)) resetTable();
    seeRow(i);
    const box = $("#rowTools").getBoundingClientRect();
    if (box.top > innerHeight - 210 || box.top < 110)
        window.scrollTo({
            top: window.scrollY + box.top - 105,
            behavior: "smooth",
        });
}
function showPeek(n) {
    const next = n.edges.map((e) => linkIndex(...e)).join("");
    $("#peek").innerHTML =
        '<div class="flex"><span class="refNum">' +
        num(n.i) +
        "</span><b>" +
        esc(n.title) +
        '</b><span class="mono dim">' +
        esc(n.id) +
        '</span></div><div class="flex"><span class="dim">去向</span>' +
        next +
        '</div><div class="flex"><button onclick="revealTable()">定位表行 ↓</button><button class="primary" onclick="openSelected()">查看节点 ↗</button></div>';
}
function openSelected() {
    if (document.fullscreenElement) document.exitFullscreen();
    go(N[focusIndex].id);
}
function revealTable() {
    const el = $("#graphFrame");
    if (el.classList.contains("wide")) el.classList.remove("wide");
    if (document.fullscreenElement) {
        document.exitFullscreen().then(() => locateStep(focusIndex));
        return;
    }
    locateStep(focusIndex);
}
function focusChart(i, move = true, restoreSize = false) {
    if (!$("#workflowChart")) {
        if (N[i]) go(N[i].id);
        return;
    }
    if (!N[i] || !$("#chartPane")) return;
    focusIndex = i;
    const n = N[i],
        k = nid(i);
    $("#jumpStage").value = N.find((s) => s.group === n.group).i;
    $("#workflowChart .node.active")?.classList.remove("active");
    chartPoints[i].el.classList.add("active");
    $("#workflowChart")
        .querySelectorAll(".flowchart-link")
        .forEach((p) => {
            p.classList.toggle("outLink", p.id.startsWith("L_" + k + "_"));
            p.classList.toggle(
                "inLink",
                p.id.includes("_" + k + "_") &&
                    !p.id.startsWith("L_" + k + "_"),
            );
        });
    showPeek(n);
    seeRow(i);
    if (move) {
        const pt = chartPoints[i];
        if (restoreSize || zoomLevel < 0.56) zoomTo(1, pt);
        else centerPoint(pt);
        if (
            !document.fullscreenElement &&
            $("#graphFrame").getBoundingClientRect().top < 0 &&
            !$("#graphFrame").classList.contains("wide")
        )
            window.scrollTo({ top: 0, behavior: "smooth" });
    }
}
function centerPoint(pt) {
    const pane = $("#chartPane"),
        s = $("#workflowChart");
    pane.scrollLeft =
        parseFloat(s.style.left || "0") +
        pt.x * zoomLevel -
        pane.clientWidth / 2;
    pane.scrollTop = pt.y * zoomLevel - pane.clientHeight * 0.43;
    miniUpdate();
}
function zoomTo(z, pt) {
    const svg = $("#workflowChart"),
        pane = $("#chartPane"),
        v = svg.viewBox.baseVal;
    const p = pt || {
        x:
            (pane.scrollLeft +
                pane.clientWidth / 2 -
                parseFloat(svg.style.left || "0")) /
            zoomLevel,
        y: (pane.scrollTop + pane.clientHeight * 0.43) / zoomLevel,
    };
    zoomLevel = Math.min(3, Math.max(0.015, z));
    const pad = Math.round(pane.clientWidth * 0.42);
    const width = v.width * zoomLevel,
        height = v.height * zoomLevel;
    svg.style.width = width + "px";
    svg.style.height = height + "px";
    svg.style.left =
        (width <= pane.clientWidth
            ? Math.max(0, (pane.clientWidth - width) / 2)
            : pad) + "px";
    $("#sizer").style.width =
        (width <= pane.clientWidth ? pane.clientWidth : width + pad * 2) + "px";
    $("#sizer").style.height = height + "px";
    $("#zoomVal").textContent = Math.round(100 * zoomLevel) + "%";
    centerPoint(p);
}
function fitChart(all) {
    const pane = $("#chartPane"),
        v = $("#workflowChart").viewBox.baseVal;
    zoomTo(
        Math.min(
            (pane.clientWidth - 23) / v.width,
            all ? (pane.clientHeight - 19) / v.height : 1,
        ),
        { x: v.width / 2, y: all ? 0 : chartPoints[focusIndex].y },
    );
}
function miniUpdate() {
    const pane = $("#chartPane"),
        svg = $("#workflowChart");
    if (!pane || !svg) return;
    const band = $("#miniBand"),
        w = svg.viewBox.baseVal.width * zoomLevel,
        h = svg.viewBox.baseVal.height * zoomLevel;
    const x = pane.scrollLeft - parseFloat(svg.style.left || "0"),
        xx = Math.max(0, x);
    band.style.left = (100 * xx) / w + "%";
    band.style.width =
        (100 * Math.max(0, Math.min(w, x + pane.clientWidth) - xx)) / w + "%";
    band.style.height = 100 * Math.min(1, pane.clientHeight / h) + "%";
    band.style.top = (100 * pane.scrollTop) / h + "%";
    layoutState = {
        x: (x + pane.clientWidth / 2) / zoomLevel,
        y: (pane.scrollTop + pane.clientHeight * 0.43) / zoomLevel,
    };
}
async function toggleCanvas() {
    const frame = $("#graphFrame");
    if (document.fullscreenElement) {
        await document.exitFullscreen();
        return;
    }
    if (frame.requestFullscreen) {
        try {
            await frame.requestFullscreen();
            return;
        } catch {}
    }
    frame.classList.toggle("wide");
    $("#full").textContent = frame.classList.contains("wide")
        ? "退出全屏"
        : "全屏";
}
document.addEventListener("fullscreenchange", () => {
    if ($("#full"))
        $("#full").textContent = document.fullscreenElement
            ? "退出全屏"
            : "全屏";
});
function mountMap() {
    if (!$("#svgTemplate").content.querySelector("svg")) {
        $("#graphFrame").innerHTML =
            '<p class="rule">未能加载 Mermaid，请检查本地服务的 npm 依赖后重启。仍可查看 Mermaid 源码和下方节点表。</p>';
        updateRows();
        return;
    }
    const pane = $("#chartPane"),
        sz = $("#sizer"),
        mini = $("#miniBox"),
        savedPoint = layoutState;
    sz.append($("#svgTemplate").content.cloneNode(true));
    const svg = $("#workflowChart"),
        v = svg.viewBox.baseVal;
    const small = [
        '<svg viewBox="0 0 ' +
            v.width +
            " " +
            v.height +
            '" preserveAspectRatio="none" aria-hidden="true">',
    ];
    chartPoints = [];
    for (let g of svg.querySelectorAll("g.node")) {
        const m = g.id.match(/^flowchart-N(\d+)-/),
            a = g.transform.baseVal.consolidate().matrix;
        if (!m) continue;
        const idx = +m[1],
            n = N[idx],
            x = a.e - v.x,
            y = a.f - v.y;
        chartPoints[idx] = { x, y, el: g };
        const title = document.createElementNS(
            "http://www.w3.org/2000/svg",
            "title",
        );
        title.textContent =
            n.id +
            " · " +
            n.title +
            (n.raw.condition
                ? "\n" + n.raw.condition
                : n.raw.check
                  ? " · " + n.raw.check
                  : "");
        g.appendChild(title);
        g.dataset.index = idx;
        g.setAttribute("aria-label", title.textContent);
        g.setAttribute("role", "button");
        g.setAttribute("tabindex", "0");
        g.onkeydown = (e) => {
            if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                focusChart(idx, true);
            }
        };
        small.push(
            '<rect x="' +
                (x - 85) +
                '" y="' +
                (y - 21) +
                '" width="170" height="48" rx="10" fill="' +
                ({
                    command: "#278766",
                    validate: "#648abd",
                    gate: "#d79946",
                    cycle: "#8b76b5",
                }[symbol(n)] || "#98a7ac") +
                '"/>',
        );
    }
    mini.insertAdjacentHTML("afterbegin", small.join("") + "</svg>");
    let drag = null,
        moved = false;
    pane.onpointerdown = (e) => {
        moved = false;
        if (e.pointerType === "touch" || e.button !== 0) return;
        drag = {
            x: e.clientX,
            y: e.clientY,
            a: pane.scrollLeft,
            b: pane.scrollTop,
        };
    };
    pane.onpointermove = (e) => {
        if (!drag) return;
        if (!e.buttons) {
            drag = null;
            return;
        }
        if (!moved && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4)
            return;
        moved = true;
        pane.classList.add("moving");
        pane.setPointerCapture(e.pointerId);
        pane.scrollLeft = drag.a + drag.x - e.clientX;
        pane.scrollTop = drag.b + drag.y - e.clientY;
    };
    pane.onpointerup = pane.onpointercancel = () => {
        drag = null;
        pane.classList.remove("moving");
    };
    pane.onclick = (e) => {
        if (moved) return;
        const g = e.target.closest("g.node");
        if (!g) return;
        if (g.dataset.index != null) {
            focusChart(+g.dataset.index, zoomLevel < 0.5);
            return;
        }
        const fail = g.id.match(/-F(\d+)-/);
        if (fail) focusChart(+fail[1], false);
        else if (g.id.includes("-FIN-"))
            toast("工作流结束。最终结果以实际执行记录为准。");
    };
    pane.ondblclick = (e) => {
        const g = e.target.closest("g.node");
        if (g?.dataset.index != null) openSelected();
    };
    pane.addEventListener(
        "wheel",
        (e) => {
            if (e.ctrlKey || e.metaKey) {
                e.preventDefault();
                zoomTo(zoomLevel * (e.deltaY < 0 ? 1.15 : 1 / 1.15));
            }
        },
        { passive: false },
    );
    let lastY = 0;
    pane.onscroll = () => {
        const y = pane.scrollTop,
            delta = Math.abs(lastY - y);
        lastY = y;
        if (!drag && delta > 0 && zoomLevel > 0.4) {
            const sx =
                (pane.scrollLeft - parseFloat(svg.style.left || "0")) /
                zoomLevel;
            const candidates = chartPoints.filter(
                (pt) =>
                    pt.y * zoomLevel > y + 12 &&
                    pt.y * zoomLevel < y + pane.clientHeight - 12,
            );
            if (
                candidates.length &&
                !candidates.some(
                    (pt) =>
                        pt.x > sx + 20 &&
                        pt.x < sx + (pane.clientWidth - 20) / zoomLevel,
                )
            ) {
                const nearest = candidates.reduce((a, b) =>
                    Math.abs(a.y * zoomLevel - y - pane.clientHeight * 0.5) <
                    Math.abs(b.y * zoomLevel - y - pane.clientHeight * 0.5)
                        ? a
                        : b,
                );
                pane.scrollLeft =
                    nearest.x * zoomLevel +
                    parseFloat(svg.style.left || "0") -
                    pane.clientWidth / 2;
            }
        }
        miniUpdate();
    };
    function jumpMini(e) {
        const r = mini.getBoundingClientRect(),
            x = ((e.clientX - r.left) / r.width) * v.width,
            y = ((e.clientY - r.top) / r.height) * v.height;
        const best = chartPoints.reduce((a, b) =>
            Math.abs(a.y - y) + 0.09 * Math.abs(a.x - x) <
            Math.abs(b.y - y) + 0.09 * Math.abs(b.x - x)
                ? a
                : b,
        );
        if (zoomLevel < 0.4) zoomTo(0.95, best);
        else centerPoint(best);
    }
    mini.onpointerdown = (e) => {
        mini.setPointerCapture(e.pointerId);
        jumpMini(e);
    };
    mini.onpointermove = (e) => {
        if (e.buttons) jumpMini(e);
    };
    for (const k of ["#findStep", "#tableStatus", "#stepType"])
        $(k).oninput = updateRows;
    updateRows();
    focusChart(focusIndex, false);
    zoomTo(
        savedPoint ? zoomLevel : 0.96,
        savedPoint ||
            (focusIndex
                ? chartPoints[focusIndex]
                : {
                      x: v.width - Math.min(465, pane.clientWidth * 0.38),
                      y: 0,
                  }),
    );
    let cw = pane.clientWidth,
        ch = pane.clientHeight;
    measuring = new ResizeObserver(() => {
        if (cw !== pane.clientWidth || ch !== pane.clientHeight) {
            cw = pane.clientWidth;
            ch = pane.clientHeight;
            zoomTo(zoomLevel, chartPoints[focusIndex]);
        }
    });
    measuring.observe(pane);
}

function trail(n) {
    if (!n.trail?.length) return "";
    return (
        '<details class="routeTrail"><summary>上游分支与循环 · ' +
        n.trail.length +
        ' 层</summary><div class="links">' +
        n.trail
            .map(
                ([id, k]) =>
                    link(id) +
                    "<small>" +
                    esc(
                        {
                            then: "满足",
                            else: "否则",
                            steps: "循环体",
                            default: "默认",
                        }[k] || k,
                    ) +
                    "</small>",
            )
            .join(" → ") +
        "</div></details>"
    );
}
function renderFlow() {
    const n = cur,
        k = docKey(),
        isPair = k || (tab === 2 && n.type === "gate"),
        extra = keys(n).filter((x) => x.startsWith("guide."));
    const labels = [
        n.type === "entry"
            ? "goal · delivery_intent"
            : n.type === "gate"
              ? "决策上下文"
              : "上下文与绑定",
        roles[n.role] || n.role,
        n.op || n.raw.check || n.type,
        n.out,
        n.links.length
            ? n.links.length + " 项关联检查"
            : n.type === "validate"
              ? "检查配置"
              : "校验与约束",
    ];
    let h =
        '<div class="headrow"><div><div class="crumb"><button onclick="go(\'overview\')">工作流总览</button><i></i><b>' +
        esc(n.group) +
        "</b><i></i>" +
        group(n) +
        "</div><h1>" +
        esc(n.title) +
        '</h1><div class="subtitle">' +
        esc(n.id) +
        " " +
        (n.mode ? '<span class="tag green">' + esc(n.mode) + "</span>" : "") +
        '<span class="dim">' +
        (n.type === "entry" ? "entry.md" : "workflow.yml") +
        " · L" +
        n.line +
        "</span></div></div>" +
        controls(n) +
        "</div>";
    if (n.type === "command")
        h +=
            '<div class="titleMeta"><small>运行角色</small>' +
            treeLink(runtimeLinks[n.role]) +
            "<small>相关专业职责</small>" +
            treeLink(runtimeLinks[n.op]) +
            "</div>";
    if (n.type === "entry")
        h +=
            '<div class="titleMeta"><small>项目技能</small>' +
            '<button class="inlineRef" onclick="location.href=pages.project">sdd-workflow ' +
            ic("jump") +
            "</button></div>";
    h +=
        '<div class="tabs">' +
        tabs
            .map(
                (x, i) =>
                    '<button class="' +
                    (i === tab ? "active" : "") +
                    '" onclick="go(cur.id,' +
                    i +
                    ')"><b>' +
                    ic(i === 4 ? "linter" : x.toLowerCase()) +
                    x +
                    "</b><small>" +
                    esc(labels[i]) +
                    "</small>" +
                    (notes().some((a) => a.tab === i)
                        ? '<i class="dot"></i>'
                        : "") +
                    "</button>",
            )
            .join("") +
        "</div>";
    if (tab === 2 && extra.length)
        h +=
            '<div class="flex wrap guide"><button class="' +
            (!guide ? "selected" : "") +
            '" onclick="go(cur.id,2)">命令正文</button><small>按需指南</small>' +
            extra
                .map(
                    (g) =>
                        '<button class="' +
                        (guide === g ? "selected" : "") +
                        '" onclick="go(cur.id,2,\'' +
                        g +
                        "')\">" +
                        g.slice(6).toUpperCase() +
                        "</button>",
                )
                .join("") +
            "</div>";
    if (tab === 0 || tab === 4 || !isPrompt(n)) h += trail(n);
    if (tab === 3 || (!isPrompt(n) && tab === 2)) {
        const roads = n.edges
            .map(
                ([target, tag, detail]) =>
                    "<p>" +
                    (tag ? "<b>" + esc(tag) + "</b> → " : "") +
                    (typeof target === "number"
                        ? goButton(
                              N[target],
                              num(target) + " · " + N[target].title,
                          )
                        : esc(terminalNames[target])) +
                    (detail
                        ? '<br><span class="mono dim">' +
                          esc(detail) +
                          "</span>"
                        : "") +
                    "</p>",
            )
            .join("");
        h += panel("控制流 · 图号 " + num(n.i), roads);
    }
    const related = treeBy[runtimeLinks[k]];
    if (related)
        h +=
            '<div class="which"><b>调用点意见</b>　此处评审运行时上下文。另见 ' +
            treeLink(
                related.key,
                related.title + " · 专业提示词" +
                    (notes(related.id).length
                        ? " · " + notes(related.id).length + " 条意见"
                        : ""),
            ) +
            "</div>";
    h += toolBar(isPair) + body();
    return h;
}
function render() {
    rows = {};
    const n = cur;
    document.body.classList.toggle("mapMode", n === overview);
    if (view === "workflow") measuring?.disconnect();
    let h = skillView
        ? renderSkill(skillView)
        : tree(n)
          ? renderTree()
          : n === overview
            ? renderMap()
            : renderFlow();
    $("main").innerHTML =
        h +
        (n === overview || skillView
            ? ""
            : '<footer><button class="outlined" data-dir="-1" onclick="advance(-1)">' +
              ic("prev") +
              "上一项</button><small>" +
              (tree(n)
                  ? "按职责树顺序评审"
                  : "按目录顺序浏览 · 分支按条件执行") +
              '</small><button class="outlined" data-dir="1" onclick="advance(1)">下一项' +
              ic("next") +
              "</button></footer>");
    if (n === overview) mountMap();
    const a = $(".lenses .active");
    if (a)
        a.parentNode.scrollLeft = Math.max(
            0,
            a.offsetLeft - a.parentNode.offsetLeft - 30,
        );
    pager();
}

function chooseLanguage(v) {
    lang = v;
    render();
}

function sources() {
    return D.docs[docKey()]?.path || "workflows/sdd/workflow.yml";
}
function modal(title, h) {
    $("dialog h2").textContent = title;
    $("#inner").innerHTML = h;
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
}

// Paragraphs belong to the prompt body. Template and tab notes belong to Output.
const noteTab = (p) => (tree(cur) && /^b\d+$/.test(p) ? 0 : tab);
function key(p) {
    return [cur.id, noteTab(p), guide, p].join("|");
}
function docKey() {
    return tree(cur)
        ? cur.key
        : tab === 1 && D.docs[cur.role]
          ? cur.role
          : tab === 2
            ? guide || cur.op
            : "";
}
function edit(p) {
    const id = key(p),
        old = state.notes[id],
        part = rows[p],
        n = cur,
        section = noteTab(p);
    const scope = skillView
        ? skillView.title + " · " + skillView.name
        : tree(n)
          ? "角色树 · " + field(n, section)
          : "工作流 · " + field();
    modal(
        old ? "编辑意见" : "添加意见",
        '<div class="source">' +
            esc(scope + " / " + n.title + " / " + (guide || docKey() || n.id)) +
            " · " +
            (part.digest
                ? "输出模板"
                : p === "whole"
                  ? "整页"
                  : "段落 " + p.replace("b", "#")) +
            '</div><div class="quote">' +
            esc(part.zh) +
            "\n" +
            esc(part.en) +
            '</div><label>类型　<select id="tag">' +
            ["修改建议", "疑问", "删除", "认可", "其他"]
                .map(
                    (v) =>
                        "<option " +
                        (old?.kind === v ? "selected" : "") +
                        ">" +
                        v +
                        "</option>",
                )
                .join("") +
            '</select></label><textarea id="message" aria-label="评审意见" placeholder="写下意见或建议的替换文本…">' +
            esc(old?.body || "") +
            '</textarea><div class="edge"><div>' +
            (old
                ? '<button class="danger" id="del">删除意见</button>'
                : "<small>Ctrl + Enter 保存</small>") +
            '</div><div class="flex"><button onclick="dlg.close()">取消</button><button class="primary" id="commit">保存意见</button></div></div>',
    );
    const input = $("#message");
    input.focus();
    $("#commit").onclick = () => {
        const kind = $("#tag").value,
            body = input.value.trim() || (kind === "认可" ? "认可" : "");
        if (!body) {
            input.placeholder = "请先填写意见";
            input.focus();
            return;
        }
        state.notes[id] = {
            id,
            node: n.id,
            title: n.title,
            view: skillView
                ? skillView.name
                : tree(n)
                  ? "role-command"
                  : "workflow",
            tab: section,
            field: field(n, section),
            guide,
            doc: docKey(),
            part: p,
            source: sources(),
            line: n.line,
            ...part,
            body,
            kind,
            modified: new Date().toISOString(),
        };
        finish("意见已记录");
    };
    function finish(message) {
        save();
        dlg.close();
        nav();
        render();
        toast(local ? message : "仅保存在当前页面，请导出意见");
    }
    if (old)
        $("#del").onclick = () => {
            if (confirm("删除这条意见？")) {
                delete state.notes[id];
                finish("意见已删除");
            }
        };
    input.onkeydown = (e) => {
        if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $("#commit").click();
    };
}
function list() {
    return Object.values(state.notes).sort(
        (a, b) =>
            all.indexOf(by[a.node]) - all.indexOf(by[b.node]) ||
            a.tab - b.tab ||
            a.part.localeCompare(b.part, "en", { numeric: true }),
    );
}
function viewLabel(x) {
    if (x.node === skill.id) return "全局技能 · sdd-init";
    if (x.node === D.projectSkill.id && x.tab === 2)
        return "项目技能 · sdd-workflow";
    return x.node.startsWith("tree-") ? "Role → Command" : "Workflow";
}
function allNotes() {
    const active = list(),
        a = active.concat(state.history);
    const caption = a.length
        ? "选择「定位」查看对应段落。原文已修改、定位不明确或导入冲突时，原意见和引文保留在历史意见中。"
        : "点击段落旁的意见按钮，或使用「本页意见」。";
    modal(
        "评审意见 · " + a.length,
        '<p class="dim">' +
            caption +
            "</p>" +
            a
                .map(
                    (x, i) =>
                        '<div class="item"><div class="edge"><b>' +
                        esc(x.title) +
                        " · " +
                        esc(x.field) +
                        "</b>" +
                        (i < active.length
                            ? '<button class="outlined" data-jump="' +
                              i +
                              '">定位 ↗</button>'
                            : '<strong class="bad">历史意见 · 待核对</strong>') +
                        '</div><div class="source">' +
                        esc(
                            viewLabel(x) +
                                " / " +
                                x.node +
                                " / " +
                                (x.doc || x.field),
                        ) +
                        '</div><div class="quote">' +
                        esc(x.zh) +
                        "\n" +
                        esc(x.en) +
                        "</div><p><b>" +
                        esc(x.kind) +
                        "</b>　" +
                        esc(x.body) +
                        "</p></div>",
                )
                .join("") +
            '<button class="primary" onclick="exportBox()">导出意见</button>',
    );
    document.querySelectorAll("[data-jump]").forEach(
        (el) =>
            (el.onclick = () => {
                let x = a[el.dataset.jump];
                dlg.close();
                go(x.node, x.tab, x.guide, x.part);
            }),
    );
}
function exportBox() {
    modal(
        "导出评审意见",
        "<p>共 " +
            (list().length + state.history.length) +
            " 条意见，含 " +
            state.history.length +
            " 条历史意见，已评审 " +
            Object.keys(state.done).length +
            ' 项。</p><div class="rule">意见仅保存在当前浏览器。更换浏览器或端口前，请导出 JSON 备份。分享意见可使用 Markdown。</div><div class="flex wrap"><button class="primary" onclick="downloadFile(true)">导出 JSON · 可重新导入</button><button class="outlined" onclick="downloadFile(false)">导出 Markdown · 方便阅读</button></div>',
    );
}
function downloadFile(asJSON) {
    const a = list(),
        reviewed = Object.keys(state.done),
        out = asJSON
            ? json({
                  schema: "sdd-review/3",
                  snapshot: D.meta,
                  reviewVersion: D.reviewVersion,
                  base: D.head,
                  reviewed,
                  notes: a,
                  history: state.history,
              })
            : "# SDD Workflow 评审意见\n\n快照 " +
              D.meta +
              " · 评审规范 " +
              D.reviewVersion +
              " · 基线 " +
              D.head +
              "\n\n已评审项 " +
              reviewed.join(", ") +
              "\n\n" +
              a
                  .concat(state.history)
                  .map(
                      (x, i) =>
                          "## " +
                          (i >= a.length ? "历史意见 · 待核对 / " : "") +
                          viewLabel(x) +
                          " / " +
                          x.title +
                          " / " +
                          x.field +
                          " / " +
                          x.kind +
                          "\n\n" +
                          x.node +
                          " · " +
                          x.source +
                          " · L" +
                          x.line +
                          " · " +
                          x.doc +
                          " / " +
                          x.part +
                          "\n\n> " +
                          x.zh.replaceAll("\n", "\n> ") +
                          "\n\n> " +
                          x.en.replaceAll("\n", "\n> ") +
                          "\n\n" +
                          x.body +
                          "\n",
                  )
                  .join("\n");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
        new Blob([out], {
            type: asJSON ? "application/json" : "text/markdown;charset=utf-8",
        }),
    );
    link.download = "sdd-review-" + D.meta + (asJSON ? ".json" : ".md");
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    dlg.close();
}
$("#file").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    e.target.value = "";
    try {
        const imp = JSON.parse(await f.text());
        if (
            !["sdd-review/1", "sdd-review/2", "sdd-review/3"].includes(
                imp.schema,
            ) ||
            !Array.isArray(imp.reviewed) ||
            !Array.isArray(imp.notes) ||
            !Array.isArray(imp.history ?? [])
        )
            throw Error();
        state = mergeRecords(
            state,
            [...imp.notes, ...(imp.history || [])],
            imp.reviewed,
        );
        save();
        nav();
        render();
        toast(
            local
                ? "已合并导入，历史意见 " + state.history.length + " 条"
                : "仅保存在当前页面，请导出备份",
        );
    } catch {
        toast("无法识别文件，请选择评审页导出的 JSON");
    }
};
for (let id of ["#kind", "#reviewType", "#status", "#q"])
    $(id).oninput = () => {
        nav();
        pager();
    };
for (let opt of $("#kind").options) {
    let a = opt.value;
    opt.textContent +=
        " · " +
        N.filter(
            (n) =>
                a === "all" ||
                (a === "prompt"
                    ? isPrompt(n)
                    : a === "route"
                      ? !types[n.type]
                      : n.type === a),
        ).length;
}
$(".meta").innerHTML =
    '<a href="docs/agent-guides/role-prompt-review.md" target="_blank" rel="noopener">评审规范 ↗</a>　·　基线 ' +
    D.head +
    "<br>刷新读取 · " +
    D.meta +
    "　/　v" +
    esc(D.version);
$("#roles").innerHTML = ic("role") + "Role → Command";
$("#work").innerHTML = ic("logo") + "Workflow";
$("#init").innerHTML = ic("skill") + "sdd-init";
$("#project").innerHTML = ic("skill") + "sdd-workflow";
if (skillView) qEl.placeholder = "搜索" + skillView.title + "正文";
$("#overview").innerHTML = ic("map") + "查看流程总览";
$("#menu").setAttribute("aria-label", "评审目录");

saved();
readHash();
