"use strict";

// All templates are working-tree data. Only the isolated HTML viewer parses
// them as HTML. The source view always preserves the original characters.
function tplEscape(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");
}

function tplTokens(raw, pattern, formatToken) {
    let text = "",
        offset = 0;
    for (const match of raw.matchAll(pattern)) {
        text += tplEscape(raw.slice(offset, match.index)) + formatToken(match);
        offset = match.index + match[0].length;
    }
    return text + tplEscape(raw.slice(offset));
}

const tplSyntax = new RegExp(
    [
        /(?<comment><!--[\s\S]*?-->|\/\/.*|\/\*[\s\S]*?\*\/|^[ \t]*#.*)/,
        /(?<key>"(?:\\.|[^"\\\n])*"(?=\s*:)|<\/?[\w:.-]+)/,
        /(?<string>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`[^`\n]*`)/,
        /(?<number>\b\d+(?:\.\d+)?\b)/,
        /(?<keyword>\b(?:true|false|True|False|null|None|def|class|function|import|export|from|const|let|var|if|else|for|while|in|return|assert|async|await|raise|throw|new|try|catch|except)\b)/,
    ]
        .map((token) => token.source)
        .join("|"),
    "gm",
);

function renderTemplateSource(raw, format, filename = "") {
    const pattern =
        format === "diff" || filename.endsWith(".diff")
            ? /^(?<string>\+.*)$|^(?<removed>-.*)$|^(?<key>@@.*)$/gm
            : tplSyntax;
    const highlighted = tplTokens(raw, pattern, (match) => {
        const kind = Object.keys(match.groups).find((k) => match.groups[k]);
        return (
            '<span class="tpl-' + kind + '">' + tplEscape(match[0]) + "</span>"
        );
    });
    return '<pre class="tpl-source"><code>' + highlighted + "</code></pre>";
}

function tplBranch(label, children, open) {
    return (
        "<details" +
        (open ? " open" : "") +
        "><summary>" +
        label +
        '</summary><div class="tpl-children">' +
        children +
        "</div></details>"
    );
}

function tplJson(value, key, depth = 0) {
    const label = '<span class="tpl-key">' + tplEscape(key) + "</span>";
    if (value !== null && typeof value === "object") {
        const items = Object.entries(value);
        if (items.length) {
            const array = Array.isArray(value);
            const children = items
                .map(([k, v]) =>
                    tplJson(v, array ? "[" + k + "]" : k, depth + 1),
                )
                .join("");
            if (!depth && !array) return children;
            const size = (array ? "数组 · " : "对象 · ") + items.length;
            return tplBranch(
                label + '<span class="tpl-size">' + size + "</span>",
                children,
                depth <= 1,
            );
        }
    }
    const type = typeof value;
    const kind = type === "string" || type === "number" ? type : "keyword";
    return (
        '<div class="tpl-leaf">' +
        label +
        '<span class="tpl-' +
        kind +
        '">' +
        tplEscape(JSON.stringify(value)) +
        "</span></div>"
    );
}

function tplXml(node, depth = 0, source = new XMLSerializer()) {
    const nodes = [...node.childNodes].filter(
        (child) => child.nodeType !== Node.TEXT_NODE || child.data.trim(),
    );
    if (!node.childElementCount)
        return (
            '<div class="tpl-xml-line">' +
            tplEscape(source.serializeToString(node)) +
            "</div>"
        );
    const start = source
        .serializeToString(node.cloneNode(false))
        .replace(/\/>$/, ">");
    return tplBranch(
        '<span class="tpl-key">' + tplEscape(start) + "</span>",
        nodes.map((child) => tplXml(child, depth + 1, source)).join("") +
            '<div class="tpl-xml-line">&lt;/' +
            tplEscape(node.nodeName) +
            "&gt;</div>",
        depth <= 1,
    );
}

function tplInline(raw) {
    return tplTokens(
        raw,
        /`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]|<!--[\s\S]*?-->/g,
        ([token]) => {
            if (token.startsWith("<!--"))
                return (
                    '<span class="tpl-comment">' +
                    tplEscape(token.slice(4, -3)) +
                    "</span>"
                );
            if (token.startsWith("`"))
                return "<code>" + tplEscape(token.slice(1, -1)) + "</code>";
            if (token.startsWith("*"))
                return "<strong>" + tplEscape(token.slice(2, -2)) + "</strong>";
            return '<span class="tpl-slot">' + tplEscape(token) + "</span>";
        },
    );
}

function tplGuidance(text) {
    return '<p class="tpl-guide">' + tplEscape(text.trim()) + "</p>";
}

// Match the constructs used by the repository's forms. Guidance in HTML
// comments is part of the review, and checkboxes never record a verdict.
function tplMarkdown(raw) {
    const lines = raw.replaceAll("\r\n", "\n").split("\n");
    let i = 0,
        body = "";
    function collectUntil(end) {
        const start = i;
        while (i < lines.length && !end.test(lines[i])) i++;
        return lines.slice(start, i).join("\n");
    }
    while (i < lines.length) {
        const line = lines[i++];
        if (!line.trim()) continue;
        const h = line.match(/^(#{1,6})\s+(.+)$/);
        if (line.startsWith("```")) {
            const text = collectUntil(/^```\s*$/);
            i++;
            body += renderTemplateSource(text, line.slice(3).trim());
        } else if (line.startsWith("<!--")) {
            const parts = [line];
            while (!parts.at(-1).includes("-->") && i < lines.length)
                parts.push(lines[i++]);
            body += tplGuidance(
                parts
                    .join("\n")
                    .slice(4)
                    .replace(/-->\s*$/, ""),
            );
        } else if (h) {
            const level = Math.min(6, h[1].length + 1);
            body += "<h" + level + ">" + tplInline(h[2]) + "</h" + level + ">";
        } else if (line.startsWith("|") && /^\|\s*:?-{3}/.test(lines[i])) {
            const row = (text, tag) =>
                "<tr>" +
                text
                    .trim()
                    .slice(1)
                    .replace(/\|$/, "")
                    .split("|")
                    .map(
                        (cell) =>
                            "<" +
                            tag +
                            ">" +
                            tplInline(cell.trim()) +
                            "</" +
                            tag +
                            ">",
                    )
                    .join("") +
                "</tr>";
            i++;
            body +=
                '<div class="tpl-table"><table><thead>' +
                row(line, "th") +
                "</thead><tbody>";
            while (lines[i]?.startsWith("|")) body += row(lines[i++], "td");
            body += "</tbody></table></div>";
        } else if (/^[-*] /.test(line)) {
            body += "<ul>";
            i--;
            while (/^[-*] /.test(lines[i])) {
                let item = lines[i++].slice(2);
                while (/^  +\S/.test(lines[i])) item += " " + lines[i++].trim();
                const check = item.match(/^\[([ xX])\] /);
                body += check
                    ? '<li class="tpl-check"><input type="checkbox" disabled' +
                      (check[1] === " " ? "" : " checked") +
                      "> " +
                      tplInline(item.slice(4))
                    : "<li>" + tplInline(item);
                body += "</li>";
            }
            body += "</ul>";
        } else {
            const more = collectUntil(/^(?:\s*$|#{1,6} |[-*] |<!--|```|\|)/);
            body += "<p>" + tplInline(line + (more ? " " + more : "")) + "</p>";
        }
    }
    return '<article class="tpl-doc">' + body + "</article>";
}

function tplHtml(raw) {
    // The template element is inert. Strip navigation, requests and executable
    // content before the sandboxed frame parses anything, and deny CSS loads.
    const inert = document.createElement("template");
    inert.innerHTML = raw;
    for (const el of inert.content.querySelectorAll("*")) {
        if (
            el.namespaceURI !== "http://www.w3.org/1999/xhtml" ||
            /^(base|link|meta|script|iframe|frame|object|embed|template|noscript)$/i.test(
                el.localName,
            )
        ) {
            el.remove();
            continue;
        }
        for (const name of el.getAttributeNames()) {
            if (
                !/^(?:(?:data|aria)-.+|class|id|style|hidden|lang|dir|role|title|type|value|placeholder|checked|selected|disabled|colspan|rowspan)$/.test(
                    name,
                )
            )
                el.removeAttribute(name);
        }
    }
    const policy =
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'";
    const doc =
        '<!doctype html><meta http-equiv="Content-Security-Policy" content="' +
        policy +
        '">' +
        inert.innerHTML;
    const comments = [...raw.matchAll(/<!--([\s\S]*?)-->/g)];
    return (
        '<iframe class="tpl-frame" title="HTML 模板预览" sandbox="" referrerpolicy="no-referrer" srcdoc="' +
        tplEscape(doc) +
        '"></iframe><div class="tpl-help">' +
        "<small>静态预览，脚本与外部资源已禁用。</small>" +
        (comments.length
            ? "<details open><summary>填写指导</summary>" +
              comments.map((m) => tplGuidance(m[1])).join("") +
              "</details>"
            : "") +
        "</div>"
    );
}

function renderTemplateContent(raw, format, filename = "") {
    if (format === "markdown" || format === "md") return tplMarkdown(raw);
    if (format === "html") return tplHtml(raw);
    if (format === "json" || format === "xml") {
        try {
            let tree;
            if (format === "json") {
                tree = tplJson(JSON.parse(raw), filename || "JSON");
            } else {
                if (/<!DOCTYPE/i.test(raw)) throw Error();
                const xml = new DOMParser().parseFromString(
                    raw,
                    "application/xml",
                );
                if (xml.querySelector("parsererror")) throw Error();
                tree = tplXml(xml.documentElement);
            }
            return '<div class="tpl-tree">' + tree + "</div>";
        } catch {
            return (
                '<p class="tpl-guide">无法解析模板结构，以下为源码。</p>' +
                renderTemplateSource(raw, format, filename)
            );
        }
    }
    return renderTemplateSource(raw, format, filename);
}
