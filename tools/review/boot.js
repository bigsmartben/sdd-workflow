"use strict";

async function startReview() {
    const view = document.body.dataset.view;
    const url =
        "http://127.0.0.1:8765/" +
        {
            roles: "role-command.html",
            skill: "sdd-init.html",
            project: "sdd-workflow.html",
            workflow: "review.html",
        }[view] +
        location.hash;
    const status = document.getElementById("statusText");
    const link = document.getElementById("openReview");
    link.href = url;
    if (location.protocol === "file:") {
        // The static pages used file storage. Keep the old key intact during migration.
        let old;
        try {
            old = JSON.parse(localStorage.getItem("sdd.review.1d775e65030f"));
        } catch {
            status.textContent =
                "无法读取旧版意见。请在原浏览器中导出 JSON，再到新版导入。";
            return;
        }
        if (
            old &&
            (Object.keys(old.notes).length || Object.keys(old.done).length)
        ) {
            const snapshot = {
                schema: "sdd-review/2",
                snapshot: "1d775e65030f",
                reviewed: Object.keys(old.done),
                notes: Object.values(old.notes),
            };
            status.textContent =
                "此浏览器中有旧版评审记录。先下载备份，再打开新版，点击「导入」选择备份。旧记录会保留。";
            const backup = document.getElementById("backup");
            backup.hidden = false;
            backup.href = URL.createObjectURL(
                new Blob([JSON.stringify(snapshot)], {
                    type: "application/json",
                }),
            );
            return;
        }
        status.textContent = "服务启动后，点击下方链接打开实时评审。";
        const probe = new Image();
        probe.onload = () => location.replace(url);
        probe.src = "http://127.0.0.1:8765/ready.svg";
        return;
    }
    async function read(path) {
        const result = await fetch(path, { cache: "no-store" });
        if (!result.ok) throw Error(await result.text());
        return result.text();
    }
    function script(path) {
        return new Promise((resolve, reject) => {
            const el = document.createElement("script");
            el.src = path;
            el.onload = resolve;
            el.onerror = () => reject(Error("无法加载 " + path));
            document.head.append(el);
        });
    }
    try {
        const [json, frame] = await Promise.all([
            read("/api/review"),
            read("/tools/review/frame.html"),
        ]);
        const data = JSON.parse(json);
        window.reviewData = data;
        const template = document.createElement("template");
        template.id = "svgTemplate";
        if (view === "workflow") {
            status.textContent = "正在绘制工作流全路径…";
            try {
                await script("/mermaid.min.js");

                const m = window.mermaid;
                m.initialize({
                    startOnLoad: false,
                    securityLevel: "strict",
                    theme: "base",
                    htmlLabels: false,
                    fontFamily: "Segoe UI, Microsoft YaHei, sans-serif",
                    themeVariables: {
                        primaryColor: "#eaf3f0",
                        fontSize: "15px",
                        lineColor: "#8193a1",
                        textColor: "#243d4c",
                        edgeLabelBackground: "#ffffff",
                        fontFamily: "Segoe UI, Microsoft YaHei, sans-serif",
                    },
                    flowchart: {
                        curve: "basis",
                        nodeSpacing: 30,
                        rankSpacing: 39,
                        diagramPadding: 24,
                        padding: 13,
                        useMaxWidth: false,
                        htmlLabels: false,
                    },
                });

                const { svg } = await m.render("workflowChart", data.mmd);
                template.innerHTML = svg;
            } catch (err) {
                console.error(err);
            }
        }
        function stylesheet(name) {
            const style = document.createElement("link");
            style.rel = "stylesheet";
            style.href = "/tools/review/" + name;
            document.head.append(style);
        }
        stylesheet("review.css");
        if (view === "roles" && data.templates) {
            stylesheet("template-render.css");
            await script("/tools/review/template-render.js");
        }
        document.body.innerHTML = frame;
        document.body.append(template);
        await script("/tools/review/app.js");
    } catch (err) {
        const message = document.createElement("pre");
        message.textContent =
            "无法读取当前仓库。请检查来源文件，修正后刷新页面。\n" +
            err.message;
        document.body.replaceChildren(message);
    }
}
window.addEventListener("pageshow", (event) => {
    if (event.persisted) location.reload();
});
startReview();
