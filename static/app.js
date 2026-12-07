const input =
    document.getElementById(
        "questionInput"
    );

const sendButton =
    document.getElementById(
        "sendButton"
    );

const messages =
    document.getElementById(
        "messages"
    );

const conversation =
    document.getElementById(
        "conversation"
    );

const welcome =
    document.getElementById(
        "welcome"
    );

const targetSelect =
    document.getElementById(
        "targetSelect"
    );

const routeSelect =
    document.getElementById(
        "routeSelect"
    );

const newChatButton =
    document.getElementById(
        "newChatButton"
    );

const themeToggle = document.getElementById("themeToggle");

function applyTheme(theme) {
    const light = theme === "light";
    document.documentElement.dataset.theme = light ? "light" : "dark";
    if (themeToggle) {
        themeToggle.innerHTML = light
            ? '<span class="theme-icon" aria-hidden="true">☀️</span><span class="theme-text">Light</span>'
            : '<span class="theme-icon" aria-hidden="true">🌙</span><span class="theme-text">Dark</span>';
        themeToggle.setAttribute("aria-label", light ? "Switch to dark theme" : "Switch to light theme");
        themeToggle.setAttribute("title", light ? "Switch to dark theme (Obsidian slate)" : "Switch to light theme (Clean quartz slate)");
    }
}

try { applyTheme(localStorage.getItem("elenq_theme") || "dark"); } catch (_) { applyTheme("dark"); }
themeToggle?.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    try { localStorage.setItem("elenq_theme", next); } catch (_) {}
    applyTheme(next);
});

const analysisOverlay =
    document.getElementById(
        "analysisOverlay"
    );

const analysisClose =
    document.getElementById(
        "analysisClose"
    );

const analysisBody =
    document.getElementById(
        "analysisBody"
    );

const exampleButtons =
    document.querySelectorAll(
        ".example"
    );


const HISTORY_KEY =
    "elenq_conversation_v6";


let conversationHistory = [];

let isProcessing = false;


/* ======================================================
   BASIC HELPERS
   ====================================================== */

function escapeHTML(
    value
) {

    const div =
        document.createElement(
            "div"
        );


    div.textContent =
        String(
            value ?? ""
        );


    return div.innerHTML;

}


function safeURL(value) {
    try {
        const parsed = new URL(String(value));
        if (["https:", "http:"].includes(parsed.protocol)
            && !parsed.username && !parsed.password) {
            return parsed.href;
        }
    } catch (_) { /* Malformed model links become plain text. */ }
    return "";
}

function protectMath(value) {
    const entries = [];
    const prefix = "ELENQMATH" + crypto.getRandomValues(new Uint32Array(1))[0] + "Z";
    // Preserve code literally; protect TeX before Markdown consumes its backslashes.
    const pattern = /(```[\s\S]*?```|`[^`\n]*`)|\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|(?<!\\)\$([^\n$]+?)\$/g;
    const markdown = value.replace(pattern, (match, code, dollars, brackets, parens, inline) => {
        if (code || entries.length >= 100 || (inline && /^\d/.test(inline) && !/[\\^_=+*\/{}<>-]/.test(inline))) return match;
        const tex = dollars ?? brackets ?? parens ?? inline;
        if (!tex || tex.length > 4000) return match;
        const token = prefix + entries.length + "END";
        entries.push({token, tex, original: match, display: dollars !== undefined || brackets !== undefined});
        return token;
    });
    return {markdown, entries};
}

function restoreMath(template, entries) {
    if (!entries.length) return;
    const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) {
        if (node.parentElement?.closest("pre,code")) continue;
        let text = node.textContent;
        if (!entries.some(entry => text.includes(entry.token))) continue;
        const fragment = document.createDocumentFragment();
        while (text) {
            let next = null, offset = Infinity;
            for (const entry of entries) {
                const at = text.indexOf(entry.token);
                if (at >= 0 && at < offset) { next = entry; offset = at; }
            }
            if (!next) { fragment.append(document.createTextNode(text)); break; }
            fragment.append(document.createTextNode(text.slice(0, offset)));
            const span = document.createElement("span");
            try {
                if (typeof katex === "undefined") throw new Error("Math renderer unavailable");
                // Only the pinned renderer may generate math HTML; TeX HTML commands are disabled.
                span.innerHTML = katex.renderToString(next.tex, {displayMode: next.display,
                    throwOnError: false, trust: false, strict: "error", maxExpand: 500, maxSize: 20});
            } catch (_) { span.textContent = next.original; }
            fragment.append(span);
            text = text.slice(offset + next.token.length);
        }
        node.replaceWith(fragment);
    }
}

function renderMarkdown(text) {
    const value = String(text ?? "").slice(0, 100000);
    if (typeof marked === "undefined" || typeof DOMPurify === "undefined") {
        return escapeHTML(value).replace(/\n/g, "<br>");
    }
    try {
        // Only document formatting: model HTML cannot load resources, run code,
        // change page styles, create forms, or use SVG/MathML gadget surfaces.
        const math = protectMath(value);
        const clean = DOMPurify.sanitize(marked.parse(math.markdown, {breaks: true, gfm: true}), {
            ALLOWED_TAGS: ["p", "br", "strong", "em", "del", "s", "blockquote",
                "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "hr",
                "pre", "code", "table", "thead", "tbody", "tr", "th", "td", "a"],
            ALLOWED_ATTR: ["href", "title", "colspan", "rowspan"],
            ALLOW_DATA_ATTR: false,
            ALLOW_ARIA_ATTR: false
        });
        const template = document.createElement("template");
        template.innerHTML = clean;
        for (const link of template.content.querySelectorAll("a")) {
            const url = safeURL(link.getAttribute("href"));
            if (!url) {
                link.removeAttribute("href");
                continue;
            }
            link.href = url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
        }
        restoreMath(template, math.entries);
        return template.innerHTML;
    } catch (_) {
        return escapeHTML(value).replace(/\n/g, "<br>");
    }
}

async function postJSON(url, payload, timeoutMs = 180000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
        const response = await fetch(url, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-ELENQ-CSRF": document.querySelector('meta[name="elenq-csrf-token"]')?.content || ""
            },
            body: JSON.stringify(payload),
            signal: controller.signal
        });
        const data = await response.json();
        if (!response.ok || !data || typeof data !== "object" || data.success !== true) {
            // Keep the server-owned failed exchange addressable for "try again".
            if (typeof data?.chat_id === "string" && data.incomplete === true) {
                window.elenqAccount?.onResponse(data);
            }
            throw new Error(data?.message || "ELENQ could not complete this request.");
        }
        return data;
    } catch (error) {
        if (error.name === "AbortError") {
            throw new Error("The request timed out. Please try again.");
        }
        if (error instanceof SyntaxError) {
            throw new Error("The server returned an invalid response. Please try again.");
        }
        throw error;
    } finally {
        clearTimeout(timer);
    }
}


function resizeTextarea() {

    input.style.height =
        "auto";


    input.style.height =
        Math.min(
            input.scrollHeight,
            180
        )
        + "px";

}


function scrollToBottom() {

    requestAnimationFrame(
        () => {

            conversation.scrollTo({

                top:
                    conversation.scrollHeight,

                behavior:
                    "smooth"

            });

        }
    );

}


/* ======================================================
   HISTORY
   ====================================================== */

function historyStorageKey() {
    const userId = window.elenqAccount?.session?.user?.id;
    // Legacy history remains available only through explicit account import.
    return typeof userId === "string" && userId ? `${HISTORY_KEY}:${userId}` : null;
}

function saveHistory() {
    conversationHistory = conversationHistory.slice(-12).map(item => ({
        role: item.role,
        content: String(item.content || "").slice(0, 7000)
    }));
    try {
        const key = historyStorageKey();
        if (key) localStorage.setItem(key, JSON.stringify(conversationHistory));
    } catch (_) {
        console.warn("ELENQ history could not be saved in this browser.");
    }
}


function loadHistory() {

    try {
        const key = historyStorageKey();
        if (!key) {
            conversationHistory = [];
            return;
        }


        const saved =
            JSON.parse(

                localStorage.getItem(
                    key
                )
                || "[]"

            );


        if (
            !Array.isArray(
                saved
            )
        ) {

            conversationHistory = [];

            return;

        }


        conversationHistory =
            saved
                .filter(
                    item => {

                        return (
                            item

                            && [
                                "user",
                                "assistant"
                            ].includes(
                                item.role
                            )

                            && typeof item.content
                                === "string"
                        );

                    }
                )
                .slice(-12)
                .map(item => ({role: item.role, content: item.content.slice(0, 7000)}));


    } catch (error) {

        conversationHistory = [];

    }

}


/* ======================================================
   LOCAL WEBGPU AI
   ====================================================== */


class LocalAIClient {
    constructor() {
        this.supported = "gpu" in navigator && typeof Worker !== "undefined";
        this.worker = null;
        this.ready = false;
        this.failed = false;
        this.pending = new Map();
        this.counter = 0;
        this.progressListener = null;
        this.loadTimer = null;
        this.cancelTimer = null;
        this.cancelling = null;
        this.progress = 0;
        this.lastError = !this.supported ? (typeof isSecureContext !== 'undefined' && !isSecureContext
            ? 'Open ELENQ using HTTPS or localhost to enable WebGPU.'
            : 'This browser does not expose WebGPU. In Chrome, check Settings > System > Use graphics acceleration when available, then relaunch.') : '';
        this.stage = "";
        this.errorCode = "";
        this.disabled = false;
    }

    snapshot() {
        return {supported:this.supported, ready:this.ready, progress:this.progress,
            status:!this.supported ? "unsupported" : this.disabled ? "disabled" : this.failed ? "unavailable" : this.ready ? "ready" : this.worker ? "loading" : "idle",
            message:this.lastError, stage:this.stage, errorCode:this.errorCode};
    }
    notify() {
        if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("elenq-local-status",{detail:this.snapshot()}));
    }
    retry() {
        this.stop(); this.disabled=false; this.failed=false; this.lastError=""; this.errorCode=""; this.stage=""; this.progress=0; this.start();
    }
    stop() {
        this.fail("Local acceleration paused."); this.disabled=true; this.failed=false; this.notify();
    }
    fail(message) {
        this.ready = false;
        this.failed = true;
        clearTimeout(this.loadTimer);
        clearTimeout(this.cancelTimer);
        this.cancelling = null;
        this.worker?.terminate();
        this.worker = null;
        for (const pending of this.pending.values()) {
            clearTimeout(pending.timer);
            pending.reject(new Error(message));
        }
        this.pending.clear();
        this.lastError = message;
        this.notify();
    }

    start() {
        if (!this.supported || this.worker || this.failed || this.disabled) return;
        try {
            this.worker = new Worker("/static/local_ai_worker.js?v=20261103", {type: "module"});
            // First download is optional background preparation, never a request dependency.
            this.loadTimer = setTimeout(() => this.fail("Local model loading timed out. Retry when your connection is ready."), 300000);
            this.worker.onmessage = event => {
                const message = event.data || {};
                if (message.type === "progress") {
                    this.progress = Math.max(0,Math.min(1,Number(message.progress)||0));
                    this.stage = String(message.stage || "Loading local model").slice(0, 180);
                    this.notify();
                    this.progressListener?.(message);
                    return;
                }
                if (message.type === "ready") {
                    clearTimeout(this.loadTimer);
                    this.ready = true;
                    this.progress=1; this.lastError=""; this.errorCode=""; this.stage="Ready"; this.notify();
                    console.info("ELENQ local analysis ready:", message.model);
                    return;
                }
                if (message.type === "engine_error") {
                    this.errorCode = String(message.code || "model_load").slice(0, 40);
                    this.fail(String(message.message || "Local WebGPU engine is unavailable.").slice(0, 400));
                    return;
                }
                if (message.type === "cancelled" && message.id === this.cancelling) {
                    clearTimeout(this.cancelTimer); this.cancelling = null;
                    this.stage = "Ready"; this.notify(); return;
                }
                const pending = this.pending.get(message.id);
                if (!pending) return;
                if (!["result", "task_error"].includes(message.type)) return;
                clearTimeout(pending.timer);
                this.pending.delete(message.id);
                if (message.type === "result") {
                    this.lastError = ""; this.notify(); pending.resolve(message.result);
                } else {
                    this.lastError = String(message.message || "Local analysis could not be validated.").slice(0, 300);
                    this.notify(); const failure = new Error(this.lastError); failure.code = message.code || "validation_failed"; pending.reject(failure);
                }
            };
            this.worker.onerror = () => this.fail("Local worker could not load. Check the browser console for blocked scripts, then retry.");
            this.worker.onmessageerror = () => this.fail("Local WebGPU message failed.");
            this.worker.postMessage({type: "load"});
            this.notify();
        } catch (_) {
            this.fail("Local WebGPU AI could not start.");
        }
    }

    request(type, payload = {}, timeoutMs = 10000) {
        if (!this.worker || !this.ready || this.failed) {
            return Promise.reject(new Error("Local WebGPU AI is unavailable or still loading."));
        }
        if (this.pending.size || this.cancelling) {
            return Promise.reject(new Error("Local WebGPU AI is busy."));
        }
        const id = "local_" + (++this.counter);
        return new Promise((resolve, reject) => {
            // Cancel only this generation. Keep successfully loaded model weights.
            const timer = setTimeout(() => {
                this.pending.delete(id); this.cancelling = id;
                this.lastError = "The previous local task exceeded its time budget; remote fallback can continue.";
                this.stage = "Stopping previous task"; this.notify();
                reject(new Error("Local analysis timed out."));
                this.cancelTimer = setTimeout(() => this.fail("Local generation did not stop. Retry the browser accelerator."), 2000);
                try { this.worker.postMessage({type: "cancel", id}); }
                catch (_) { this.fail("Local generation could not be stopped. Retry the browser accelerator."); }
            }, timeoutMs);
            this.pending.set(id, {resolve, reject, timer});
            try {
                this.worker.postMessage({...payload, id, type});
            } catch (_) {
                this.fail("Local WebGPU task could not be sent.");
            }
        });
    }

    analyzeCouncil(task) {
        const requestedWait = Number(task?.max_wait_ms);
        const wait = Number.isFinite(requestedWait) ? Math.min(20000, requestedWait) : 12000;
        if (wait < 500) return Promise.reject(new Error("Local analysis skipped to preserve the final answer budget."));
        return this.request("analyze_council", {task}, wait);
    }

    compressHistory(history) {
        return this.request("compress_history", {history}, 6000);
    }
}


const localAI =
    new LocalAIClient();


// Device preference only; Council never waits for a model download.
try { localAI.disabled = localStorage.getItem("elenq_local_ai_enabled") === "false"; } catch (_) {}
localAI.start();
window.elenqLocalAI = {state:()=>localAI.snapshot(),enable:()=>localAI.retry(),disable:()=>localAI.stop(),
    seo:text=>localAI.request("seo_draft",{text},20000)};


/* ======================================================
   MESSAGE UI
   ====================================================== */

function addUserMessage(
    text
) {

    const wrapper =
        document.createElement(
            "div"
        );


    wrapper.className =
        "message message-user";


    wrapper.innerHTML = `
        <div class="user-bubble">
            ${escapeHTML(text)}
        </div>
    `;


    messages.appendChild(
        wrapper
    );


    return wrapper;

}


function addAssistantShell() {

    const wrapper =
        document.createElement(
            "div"
        );


    wrapper.className =
        "message message-assistant";


    wrapper.innerHTML = `
        <div class="assistant-card">

            <div class="thinking">

                <span class="thinking-dot"></span>

                <div>

                    <strong class="thinking-title">
                        Examining query...
                    </strong>

                    <small class="thinking-detail">
                        Routing and selecting the required verification path.
                    </small>

                </div>

            </div>

        </div>
    `;


    messages.appendChild(
        wrapper
    );


    return wrapper;

}


function updateThinking(
    wrapper,
    title,
    detail
) {

    const titleElement =
        wrapper.querySelector(
            ".thinking-title"
        );


    const detailElement =
        wrapper.querySelector(
            ".thinking-detail"
        );


    if (titleElement) {

        titleElement.textContent =
            title;

    }


    if (detailElement) {

        detailElement.textContent =
            detail;

    }

}


/* ======================================================
   RESPONSE META
   ====================================================== */

function metadataHTML(
    data
) {

    let html = `
        <span class="meta-chip meta-route">
            ${escapeHTML(
                data.route
                || "Direct"
            )}
        </span>
    `;


    if (
        data.agreement
            !== null

        && data.agreement
            !== undefined
    ) {

        html += `
            <span class="meta-chip meta-agreement">

                ${data.council_analysis?.final_state_from_best ? "Best measured agreement" : "Model Agreement"}

                <b>
                    ${escapeHTML(
                        data.agreement
                    )}%
                </b>

            </span>

            <span class="meta-chip">

                Target

                <b>
                    ${escapeHTML(
                        data.agreement_target
                    )}%
                </b>

            </span>
        `;


        if (
            data.agreement_gap
                !== null

            && data.agreement_gap
                !== undefined
            && !data.council_analysis?.unmapped_challenges?.length
        ) {

            html += `
                <span class="meta-chip meta-gap">

                    Remaining

                    <b>
                        ${escapeHTML(
                            data.agreement_gap
                        )}%
                    </b>

                </span>
            `;

        }

    } else if (
        data.route === "Council"
        || data.route === "Deep Verify"
    ) {

        html += `
            <span class="meta-chip meta-muted">
                Agreement unavailable
            </span>
        `;

    }


    if (
        data.evidence_status
    ) {

        if (
            data.evidence_confidence
                !== null

            && data.evidence_confidence
                !== undefined
        ) {

            html += `
                <span class="meta-chip meta-evidence">

                    Evidence Confidence

                    <b>
                        ${escapeHTML(
                            data.evidence_confidence
                        )}%
                    </b>

                </span>
            `;

        } else {

            html += `
                <span class="meta-chip meta-muted">

                    Evidence:
                    ${escapeHTML(
                        data.evidence_status
                    )}

                </span>
            `;

        }

    }


    if (data.incomplete || data.status === "unavailable") {
        html += `<span class="meta-chip meta-gap">${data.status === "unavailable" ? "Response unavailable" : "Response incomplete"}</span>`;
    } else if (data.status === "degraded") {
        html += '<span class="meta-chip meta-muted">Limited response · see Response Trail</span>';
    }
    const unclassified = data.council_analysis?.unmapped_challenges?.length || 0;
    if (unclassified) html += `<span class="meta-chip meta-gap">Agreement covers mapped claims · ${escapeHTML(unclassified)} unclassified public challenge(s)</span>`;
    const quorum = data.council_analysis?.quorum;
    if (Number.isInteger(quorum)) {
        const debated = data.council_analysis?.challenge_completed === true;
        html += `<span class="meta-chip ${debated ? "" : "meta-gap"}">${debated
            ? "Cross-model debate completed" : quorum < 2
                ? "Debate unavailable: fewer than 2 models" : "No valid cross-model rebuttal received"}</span>`;
        const expected = data.council_analysis?.expected_quorum ?? 3;
        html += `<span class="meta-chip ${quorum < expected ? "meta-muted" : ""}">
            Council quorum: ${escapeHTML(quorum)}/${escapeHTML(expected)}
            ${quorum < expected ? " · degraded" : ""}</span>`;
    }

    html += `
        <span class="meta-chip meta-time">
            ${escapeHTML(
                data.time ?? "—"
            )}s
        </span>
    `;


    return html;

}


/* ======================================================
   RESPONSE BUTTONS
   ====================================================== */

function getRounds(
    data
) {

    const analysis =
        data.council_analysis
        || {};


    return Array.isArray(
        analysis.rounds
    )
        ? analysis.rounds
        : [];

}


function responseActionsHTML(
    data
) {

    const rounds =
        getRounds(
            data
        );


    const hasDebate = rounds.length > 0 || Boolean(data.council_analysis);


    const hasTrail =
        Array.isArray(
            data.decision_trail
        )
        && data.decision_trail.length > 0;


    const hasAnalysis =
        Boolean(
            data.council_analysis
        );


    const hasEvidence =
        Boolean(
            data.evidence_report
            || data.evidence_status
        );


    if (
        !hasDebate
        && !hasTrail
        && !hasAnalysis
        && !hasEvidence
    ) {

        return "";

    }


    return `
        <div class="response-actions">

            ${
                hasDebate

                    ? `
                        <button
                            type="button"
                            class="response-action"
                            data-panel="debate"
                        >
                            <span>
                                View Debate
                            </span>

                            <span class="action-arrow" aria-hidden="true">
                                ↗
                            </span>
                        </button>
                    `

                    : ""
            }

            ${
                hasTrail

                    ? `
                        <button
                            type="button"
                            class="response-action"
                            data-panel="trail"
                        >
                            <span>
                                Response Trail
                            </span>

                            <span class="action-arrow" aria-hidden="true">
                                ↗
                            </span>
                        </button>
                    `

                    : ""
            }

            ${
                hasEvidence

                    ? `
                        <button
                            type="button"
                            class="response-action"
                            data-panel="evidence"
                        >
                            <span>
                                Evidence
                            </span>

                            <span class="action-arrow" aria-hidden="true">
                                ↗
                            </span>
                        </button>
                    `

                    : ""
            }

            ${
                hasAnalysis

                    ? `
                        <button
                            type="button"
                            class="response-action response-action-primary"
                            data-panel="overview"
                        >
                            <span>
                                Council Analysis
                            </span>

                            <span class="action-arrow" aria-hidden="true">
                                →
                            </span>
                        </button>
                    `

                    : ""
            }

        </div>
    `;

}


function showAssistantResponse(
    wrapper,
    data
) {

    wrapper.innerHTML = `
        <div class="assistant-card">

            <div class="response-meta">
                ${metadataHTML(data)}
            </div>

            <div class="answer markdown-body">
                ${renderMarkdown(
                    data.final_answer
                )}
            </div>

            ${responseActionsHTML(data)}

            ${
                Array.isArray(
                    data.models_used
                )
                && data.models_used.length

                    ? `
                        <div class="model-line">

                            ${
                                escapeHTML(
                                    data.models_used.length
                                )
                            }

                            model record${
                                data.models_used.length === 1
                                    ? ""
                                    : "s"
                            }

                        </div>
                    `

                    : ""
            }

        </div>
    `;


    for (const asset of Array.isArray(data.images) ? data.images.slice(0,1) : []) {
        if (!/^\/api\/v1\/media\/assets\/[A-Za-z0-9_-]{20,60}$/.test(asset?.url || "")) continue;
        const figure=document.createElement("figure");figure.className="generated-image";
        const picture=document.createElement("img");picture.src=asset.url;picture.alt="Image generated for your request";
        picture.loading="lazy";picture.addEventListener("error",()=>{picture.remove();link.textContent="Image expired or unavailable";link.removeAttribute("href");});
        const link=document.createElement("a");link.href=asset.url+"?download=1";link.textContent="Download image · saved for 30 days";
        figure.append(picture,link);wrapper.querySelector(".assistant-card").append(figure);
    }

    wrapper
        .querySelectorAll(
            "[data-panel]"
        )
        .forEach(
            button => {

                button.addEventListener(
                    "click",
                    () => {

                        openPanel(
                            data,
                            button.dataset.panel
                        );

                    }
                );

            }
        );

}


function showError(
    wrapper,
    message
) {

    wrapper.innerHTML = `
        <div class="assistant-card">

            <div class="error-box">
                ${escapeHTML(message)}
            </div>

        </div>
    `;

}


/* ======================================================
   ANALYSIS RENDERING
   ====================================================== */

function renderClaimPositions(
    positions
) {

    if (
        !Array.isArray(
            positions
        )
    ) {

        return "";

    }


    return positions
        .map(
            item => `
                <div class="position-row">

                    <span>
                        Model ${escapeHTML(
                            item.model
                            || "?"
                        )}
                    </span>

                    <p>
                        ${escapeHTML(
                            item.position
                            || ""
                        )}
                    </p>

                </div>
            `
        )
        .join("");

}


function renderBeforeDebate(
    data
) {

    const analysis =
        data.council_analysis
        || {};


    const initial =
        analysis.initial_context
        || {};


    return `
        <section class="analysis-section">

            <div class="section-heading">

                <span>
                    00
                </span>

                <div>

                    <h2>
                        Before Debate
                    </h2>

                    <p>
                        Independent positions,
                        shared ground and initial disagreements.
                    </p>

                </div>

            </div>

            ${Array.isArray(initial.positions) ? initial.positions.map(member => `
                <article class="timeline-card">
                    <div class="turn-head">
                        <span>Model ${escapeHTML(member.member_id || "?")}</span>
                        <code>${escapeHTML(member.provider || "")} · ${escapeHTML(member.model || "")}</code>
                    </div>
                    <div class="markdown-body debate-statement">${renderMarkdown(member.answer || "")}</div>
                </article>
            `).join("") : ""}

            ${
                initial.summary

                    ? `
                        <div class="context-box">
                            ${escapeHTML(
                                initial.summary
                            )}
                        </div>
                    `

                    : ""
            }

            ${
                Array.isArray(
                    initial.shared_ground
                )
                && initial.shared_ground.length

                    ? `
                        <h3>
                            Shared ground
                        </h3>

                        <div class="shared-list">

                            ${
                                initial.shared_ground
                                    .map(
                                        item => `
                                            <div>
                                                ✓ ${escapeHTML(item)}
                                            </div>
                                        `
                                    )
                                    .join("")
                            }

                        </div>
                    `

                    : ""
            }

            <h3>
                Initial claim comparison
            </h3>

            <div class="claim-list">

                ${
                    Array.isArray(
                        initial.claims
                    )
                    && initial.claims.length

                        ? initial.claims
                            .map(
                                claim => `

                                    <div class="claim-card">

                                        <div class="claim-top">

                                            <span>
                                                ${escapeHTML(
                                                    claim.id
                                                    || ""
                                                )}
                                            </span>

                                            <strong>
                                                ${escapeHTML(
                                                    claim.agreement_percent
                                                    ?? "—"
                                                )}%
                                            </strong>

                                        </div>

                                        <h4>
                                            ${escapeHTML(
                                                claim.claim
                                                || ""
                                            )}
                                        </h4>

                                        ${
                                            claim.what_differs

                                                ? `
                                                    <p>
                                                        ${escapeHTML(
                                                            claim.what_differs
                                                        )}
                                                    </p>
                                                `

                                                : ""
                                        }

                                        ${
                                            renderClaimPositions(
                                                claim.positions
                                            )
                                        }

                                    </div>
                                `
                            )
                            .join("")

                        : `
                            <div class="analysis-empty">

                                Structured disagreement mapping
                                was unavailable for this run.

                            </div>
                        `
                }

            </div>

        </section>
    `;

}


function renderDebate(
    data
) {

    const analysis =
        data.council_analysis
        || {};


    const rounds =
        Array.isArray(
            analysis.rounds
        )
            ? analysis.rounds
            : [];


    const remaining =
        Array.isArray(
            analysis.remaining_disagreements
        )
            ? analysis.remaining_disagreements
            : [];


    let html =
        renderBeforeDebate(
            data
        );


    html += `
        <section class="analysis-section">

            <div class="section-heading">

                <span>
                    01
                </span>

                <div>

                    <h2>
                        Debate Timeline
                    </h2>

                    <p>
                        Public challenges, rebuttals
                        and position updates.
                    </p>

                </div>

            </div>
    `;


    if (!rounds.length) {

        html += `
            <div class="analysis-empty">
                No complete cross-debate round was recorded.
            </div>
        `;

    }


    rounds.forEach(
        round => {

            const turns =
                Array.isArray(
                    round.turns
                )
                    ? round.turns
                    : [];


            html += `
                <div class="round-card">

                    <div class="round-title">

                        <span>
                            ROUND ${escapeHTML(
                                round.round
                            )}
                        </span>

                        <strong>

                            ${
                                round.agreement_before
                                    !== null

                                && round.agreement_before
                                    !== undefined

                                    ? escapeHTML(
                                        round.agreement_before
                                    )
                                    + "%"

                                    : "?"
                            }

                            <span>
                                →
                            </span>

                            ${
                                round.agreement_after
                                    !== null

                                && round.agreement_after
                                    !== undefined

                                    ? escapeHTML(
                                        round.agreement_after
                                    )
                                    + "%"

                                    : "?"
                            }

                        </strong>

                    </div>

                    <div class="timeline">
            `;


            turns.forEach(
                turn => {

                    const responses =
                        Array.isArray(
                            turn.claim_responses
                        )
                            ? turn.claim_responses
                            : [];


                    const changed =
                        responses.some(
                            item =>
                                item.changed
                                === true
                        );


                    html += `
                        <article class="timeline-turn">

                            <div class="timeline-node">
                                ${escapeHTML(
                                    turn.member_id
                                    || "?"
                                )}
                            </div>

                            <div class="timeline-card">

                                <div class="turn-head">

                                    <span>
                                        Model
                                        ${escapeHTML(
                                            turn.member_id
                                            || "?"
                                        )}
                                    </span>

                                    <code>
                                        ${escapeHTML(
                                            [turn.provider, turn.model].filter(Boolean).join(" · ")
                                        )}
                                    </code>

                                    ${
                                        turn.status === "no_response"
                                            ? "<b>NO RESPONSE · PRIOR STANCE RETAINED</b>"
                                            : turn.status === "retained"
                                            ? "<b>PRIOR STANCE RETAINED</b>"
                                            : changed
                                            ? `
                                                <b>
                                                    STANCE CHANGED
                                                </b>
                                            `

                                            : ""
                                    }

                                </div>

                                <div class="markdown-body debate-statement">

                                    ${renderMarkdown(
                                        turn.public_statement
                                        || ""
                                    )}

                                </div>

                                ${
                                    responses
                                        .map(
                                            response => `

                                                <div class="rebuttal-card">

                                                    <div class="rebuttal-head">

                                                        <span>
                                                            ${escapeHTML(
                                                                response.claim_id
                                                                || "GENERAL"
                                                            )}
                                                        </span>

                                                        ${
                                                            response.addresses_model

                                                                ? `
                                                                    <small>
                                                                        → Model
                                                                        ${escapeHTML(
                                                                            response.addresses_model
                                                                        )}
                                                                    </small>
                                                                `

                                                                : ""
                                                        }

                                                    </div>

                                                    <p>
                                                        ${escapeHTML(
                                                            response.response
                                                            || ""
                                                        )}
                                                    </p>

                                                    ${
                                                        response.changed

                                                            ? `
                                                                <div class="change-box">

                                                                    <strong>
                                                                        Updated position
                                                                    </strong>

                                                                    <p>
                                                                        ${escapeHTML(
                                                                            response.new_position
                                                                            || ""
                                                                        )}
                                                                    </p>

                                                                    <small>
                                                                        ${escapeHTML(
                                                                            response.change_reason
                                                                            || ""
                                                                        )}
                                                                    </small>

                                                                </div>
                                                            `

                                                            : ""
                                                    }

                                                </div>
                                            `
                                        )
                                        .join("")
                                }

                            </div>

                        </article>
                    `;

                }
            );


            html += `
                    </div>

                </div>
            `;

        }
    );


    html += `
        </section>

        <section class="analysis-section">

            <div class="section-heading">

                <span>
                    02
                </span>

                <div>

                    <h2>
                        What Still Disagrees
                    </h2>

                    <p>
                        Residual disagreement ELENQ
                        did not force into consensus.
                    </p>

                </div>

            </div>

            ${
                remaining.length

                    ? remaining
                        .map(
                            item => `

                                <div class="remaining-card">

                                    <div>

                                        <strong>
                                            ${escapeHTML(
                                                item.claim
                                                || ""
                                            )}
                                        </strong>

                                        <span>
                                            ${escapeHTML(
                                                item.agreement
                                                ?? "—"
                                            )}%
                                            agreed
                                        </span>

                                    </div>

                                    <p>
                                        ${escapeHTML(
                                            item.what_differs
                                            || ""
                                        )}
                                    </p>

                                    ${
                                        renderClaimPositions(
                                            item.positions
                                        )
                                    }

                                </div>
                            `
                        )
                        .join("")

                    : `
                        <div class="resolved-box">
                            ${analysis.final_agreement == null
                                ? "Disagreement could not be measured reliably in this run."
                                : analysis.unmapped_challenges?.length
                                    ? "Public challenges below remain outside the measured claim agreement."
                                    : "No material residual disagreement recorded."}
                        </div>
                    `
            }
            ${(analysis.unmapped_challenges || []).map(item => `
                <div class="remaining-card">
                    <strong>Unclassified public challenge · Model ${escapeHTML(item.member_id)} → ${escapeHTML(item.addresses_model)}</strong>
                    <p>${escapeHTML(item.response)}</p>
                    <p>${escapeHTML(item.new_position)}</p>
                </div>`).join("")}


        </section>
    `;


    return html;

}


function renderEvidenceSection(
    data
) {

    const report =
        data.evidence_report;


    if (!report || evidenceConfidenceLabel(data) === "Not required") {

        return `
            <section class="analysis-section analysis-section-first">

                <div class="section-heading">

                    <span>
                        EV
                    </span>

                    <div>

                        <h2>
                            Evidence Layer
                        </h2>

                        <p>
                            ${escapeHTML(evidenceConfidenceLabel(data) === "Unavailable"
                                ? "External evidence was required but could not be checked."
                                : "External evidence was not required.")}
                        </p>

                    </div>

                </div>

            </section>
        `;

    }


    if (!report.success) {

        return `
            <section class="analysis-section analysis-section-first">

                <div class="section-heading">

                    <span>
                        EV
                    </span>

                    <div>

                        <h2>
                            Evidence Layer
                        </h2>

                        <p>
                            Evidence Confidence is separate
                            from Model Agreement.
                        </p>

                    </div>

                </div>

                <div class="evidence-unavailable">

                    <strong>
                        Evidence unavailable
                    </strong>

                    <p>
                        ${escapeHTML(
                            report.error
                            || "Evidence check could not finish."
                        )}
                    </p>

                </div>

            </section>
        `;

    }


    const claims =
        Array.isArray(
            report.claims
        )
            ? report.claims
            : [];


    return `
        <section class="analysis-section analysis-section-first">

            <div class="section-heading">

                <span>
                    EV
                </span>

                <div>

                    <h2>
                        Evidence Layer
                    </h2>

                    <p>
                        Evidence Confidence is separate
                        from Model Agreement.
                    </p>

                </div>

            </div>

            <div class="evidence-summary-box">

                <div>

                    <span>
                        Evidence Confidence
                    </span>

                    <strong>
                        ${
                            report.confidence
                                !== null

                            && report.confidence
                                !== undefined

                                ? escapeHTML(
                                    report.confidence
                                )
                                + "%"

                                : "Not scored"
                        }
                    </strong>

                </div>

                <p>
                    ${escapeHTML(
                        report.summary
                        || ""
                    )}
                </p>

            </div>

            ${report.search_suggestions_html ? `<iframe class="search-suggestions" title="Google Search suggestions"
                sandbox="allow-popups allow-popups-to-escape-sandbox" referrerpolicy="no-referrer"
                srcdoc="${escapeHTML(`<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data: https://www.gstatic.com; base-uri 'none'; form-action 'none'">${report.search_suggestions_html}`)}"></iframe>` : ""}
            <div class="evidence-grid">

                ${
                    claims
                        .map(
                            claim => {

                                const sources =
                                    Array.isArray(
                                        claim.sources
                                    )
                                        ? claim.sources
                                        : [];


                                const links =
                                    sources
                                        .map(
                                            source => {

                                                const url =
                                                    safeURL(
                                                        source.url
                                                    );


                                                if (!url) {

                                                    return "";

                                                }


                                                return `
                                                    <a
                                                        class="source-link"
                                                        href="${escapeHTML(url)}"
                                                        target="_blank"
                                                        rel="noopener noreferrer"
                                                    >
                                                        ${escapeHTML(
                                                            source.domain
                                                            || source.title
                                                            || "Source"
                                                        )}
                                                    </a>
                                                `;

                                            }
                                        )
                                        .join("");


                                return `
                                    <div class="evidence-claim">

                                        <div class="evidence-claim-top">

                                            <strong>
                                                ${escapeHTML(
                                                    claim.claim
                                                    || ""
                                                )}
                                            </strong>

                                            <span>
                                                ${typeof claim.support_score === "number" ? escapeHTML(claim.support_score)+"%" : "Source linked"}
                                            </span>

                                        </div>

                                        <p>
                                            ${escapeHTML(
                                                claim.note
                                                || ""
                                            )}
                                        </p>

                                        ${
                                            links

                                                ? `
                                                    <div class="source-links">
                                                        ${links}
                                                    </div>
                                                `

                                                : ""
                                        }

                                    </div>
                                `;

                            }
                        )
                        .join("")
                }

            </div>

        </section>
    `;

}


function renderTrail(
    data
) {

    const models =
        Array.isArray(
            data.models_used
        )
            ? data.models_used
            : [];


    const trail =
        Array.isArray(
            data.decision_trail
        )
            ? data.decision_trail
            : [];


    return `
        <section class="analysis-section analysis-section-first">

            <div class="section-heading">

                <span>
                    TR
                </span>

                <div>

                    <h2>
                        Response Trail
                    </h2>

                    <p>
                        Orchestration events.
                        This is not hidden model reasoning.
                    </p>

                </div>

            </div>

            <div class="trail-list">

                ${
                    trail.length

                        ? trail
                            .map(
                                (
                                    item,
                                    index
                                ) => `

                                    <div class="trail-row">

                                        <span>
                                            ${String(
                                                index + 1
                                            ).padStart(
                                                2,
                                                "0"
                                            )}
                                        </span>

                                        <p>
                                            ${escapeHTML(item)}
                                        </p>

                                    </div>
                                `
                            )
                            .join("")

                        : `
                            <div class="analysis-empty">
                                No response trail available.
                            </div>
                        `
                }

            </div>

        </section>

        <section class="analysis-section">

            <div class="section-heading">

                <span>
                    MP
                </span>

                <div>

                    <h2>
                        Model Passport
                    </h2>

                    <p>
                        Remote models that actually participated.
                    </p>

                </div>

            </div>

            <div class="passport-grid">

                ${
                    models.length

                        ? models
                            .map(
                                item => `

                                    <div class="passport-row">

                                        <span>
                                            ${escapeHTML(
                                                item.role
                                                || "Model"
                                            )}
                                        </span>

                                        <code>
                                            ${escapeHTML(
                                                [item.provider, item.model].filter(Boolean).join(" · ") || "Unknown"
                                            )}
                                        </code>

                                    </div>
                                `
                            )
                            .join("")

                        : `
                            <div class="analysis-empty">
                                No model passport available.
                            </div>
                        `
                }

            </div>

        </section>
    `;

}


function evidenceConfidenceLabel(data) {
    const analysis = data.council_analysis || {};
    const required = data.evidence_required ?? data.gatekeeper?.evidence_required ?? analysis.evidence_required;
    const status = data.evidence_status || analysis.evidence_status;
    // The request's evidence policy wins over stale or missing nested reports.
    if (required === false || status === "Not required") return "Not required";
    const confidence = data.evidence_confidence ?? analysis.evidence_confidence ?? data.evidence_report?.confidence;
    if (status === "Checked" && typeof confidence === "number"
        && Number.isFinite(confidence) && confidence >= 0 && confidence <= 100) return confidence + "%";
    if (status === "Checked") return "Not scored";
    if (required === true || data.route === "Deep Verify" || status) return "Unavailable";
    return "Not required";
}


function renderStats(
    data
) {

    const analysis =
        data.council_analysis
        || {};


    return `
        ${analysis.final_state_from_best ? `<div class="context-box">
            Final synthesis used the best validated state (round ${escapeHTML(analysis.best_round ?? 0)}).
            Later public debate remains visible below.
        </div>` : ""}
        <div class="analysis-stats">

            <div class="stat-card">

                <span>
                    Model Agreement
                </span>

                <strong>
                    ${
                        analysis.final_agreement
                            !== null

                        && analysis.final_agreement
                            !== undefined

                            ? escapeHTML(
                                analysis.final_agreement
                            )
                            + "%"

                            : "Unavailable"
                    }
                </strong>

                <small>
                    Target
                    ${escapeHTML(
                        analysis.agreement_target
                        ?? data.agreement_target
                    )}%
                </small>

            </div>

            <div class="stat-card">

                <span>
                    Evidence Confidence
                </span>

                <strong>
                    ${escapeHTML(evidenceConfidenceLabel(data))}
                </strong>

                <small>
                    Separate from consensus
                </small>

            </div>

            <div class="stat-card">

                <span>
                    Debate Rounds
                </span>

                <strong>
                    ${escapeHTML(
                        analysis.round_count
                        ?? 0
                    )}
                </strong>

                <small>
                    ${escapeHTML(
                        analysis.elapsed_seconds
                        ?? data.time
                    )}
                    sec
                </small>

            </div>

            <div class="stat-card">

                <span>
                    Local Analysis
                </span>

                <strong>
                    ${escapeHTML(
                        Number(analysis.local_analysis_count || 0) + Number(analysis.server_analysis_count || 0)
                    )}
                </strong>

                <small>
                    Browser ${escapeHTML(analysis.local_analysis_count ?? 0)} · Server ${escapeHTML(analysis.server_analysis_count ?? 0)} · Remote
                    ${escapeHTML(
                        analysis.remote_analysis_count
                        ?? 0
                    )}
                </small>
                <small>${escapeHTML(analysis.local_analysis_status || 'Counts show validated runs for this response, not browser readiness.')}</small>

            </div>

        </div>
    `;

}


function renderOverview(
    data
) {

    return `
        ${renderStats(data)}

        ${renderDebate(data)}

        ${renderEvidenceSection(data)}

        ${renderTrail(data)}
    `;

}


function setPanelTitle(
    mode
) {

    const title =
        document.querySelector(
            ".analysis-title"
        );


    const kicker =
        document.querySelector(
            ".analysis-kicker"
        );


    if (
        !title
        || !kicker
    ) {

        return;

    }


    const titles = {

        overview:
            "Council Analysis",

        debate:
            "Council Debate",

        trail:
            "Response Trail",

        evidence:
            "Evidence Review"

    };


    title.textContent =
        titles[
            mode
        ]
        || "Council Analysis";


    kicker.textContent =
        "ELENQ · INTELLIGENCE, EXAMINED";

}


function openPanel(
    data,
    mode = "overview"
) {

    setPanelTitle(
        mode
    );


    if (
        mode === "debate"
    ) {

        analysisBody.innerHTML =
            renderStats(data)
            + renderDebate(data);


    } else if (
        mode === "trail"
    ) {

        analysisBody.innerHTML =
            renderTrail(data);


    } else if (
        mode === "evidence"
    ) {

        analysisBody.innerHTML =
            renderEvidenceSection(data);


    } else {

        analysisBody.innerHTML =
            renderOverview(data);

    }


    analysisOverlay
        .classList
        .add(
            "open"
        );


    analysisOverlay
        .setAttribute(
            "aria-hidden",
            "false"
        );


    document.body
        .classList
        .add(
            "analysis-open"
        );


    analysisBody.scrollTop =
        0;

}


function closeAnalysis() {

    analysisOverlay
        .classList
        .remove(
            "open"
        );


    analysisOverlay
        .setAttribute(
            "aria-hidden",
            "true"
        );


    document.body
        .classList
        .remove(
            "analysis-open"
        );

}


/* ======================================================
   LOCAL COUNCIL LOOP
   ====================================================== */


async function runLocalCouncilAnalysis(localTask, shell) {
    if (localTask?.skip_reason === 'request_circuit_open') {
        return {analysis:null, error:'Browser classification skipped; using cloud fallback.', error_code:'budget'};
    }
    if (!localAI.supported || localAI.failed || !localAI.ready || localAI.disabled) {
        const state = localAI.snapshot();
        return {analysis:null, error:state.message || 'Browser model not loaded; using cloud fallback.',
            error_code:!localAI.supported ? 'unsupported' : localAI.disabled ? 'disabled' : 'loading'};
    }
    try {
        updateThinking(shell, "Analyzing Council positions...",
            "Comparing public positions. Cloud verification validates every claim and quote.");
        return {analysis: await localAI.analyzeCouncil(localTask), error: ""};
    } catch (error) {
        const message = String(error.message || 'Local analysis skipped.');
        const code = error.code || (/timed out/i.test(message) ? 'timeout' : /busy/i.test(message) ? 'busy' : /preserve/i.test(message) ? 'budget' : 'validation_failed');
        return {analysis:null,error:message.slice(0,200),error_code:code};
    }
}

async function continueCouncilUntilFinished(initialData, shell) {
    let current = initialData;
    const started = Date.now();
    const seenTokens = new Set();
    for (let stage = 0; current.pending_council && stage < 8; stage++) {
        if (Date.now() - started > 240000) throw new Error("Council exceeded its browser time budget.");
        if (typeof current.council_token !== "string" || seenTokens.has(current.council_token)) {
            throw new Error("Invalid or repeated Council stage. Please send a new request.");
        }
        seenTokens.add(current.council_token);
        const local = await runLocalCouncilAnalysis(current.local_task, shell);
        updateThinking(shell, "Continuing Council examination...", local.analysis
            ? "Validating local claims and focusing the debate on disputed points."
            : "Local analysis unavailable. Using a bounded remote fallback when the budget allows.");
        current = await postJSON("/council/continue", {
            council_token: current.council_token,
            local_analysis: local.analysis,
            local_error: local.error,
            local_status: local.error_code || ""
        });
    }
    if (current.pending_council) throw new Error("Council reached the maximum number of stages.");
    return current;
}

/* Local history compression remains optional; original recent turns are retained. */
async function prepareHistory() {
    const history = conversationHistory.slice(-12).map(item => ({
        role: item.role, content: item.content.slice(0, 7000)
    }));
    let summary = null;
    if (history.length > 6 && localAI.ready && !localAI.failed) {
        try {
            const compressed = await localAI.compressHistory(history);
            if (typeof compressed?.summary === "string" && compressed.summary.length <= 1800) {
                summary = compressed.summary;
            }
        } catch (_) { console.info("ELENQ: local history compression skipped."); }
    }
    // The server checks every excerpt against its canonical history.
    return {history, summary};
}

/* ======================================================
   SEND MESSAGE
   ====================================================== */

async function sendQuestion() {
    if (!isProcessing && window.elenqAttachments?.hasImage()) {
        await window.elenqAttachments.send(input.value.trim());
        return;
    }

    const question =
        input.value.trim();


    if (
        !question
        || isProcessing
    ) {

        return;

    }


    isProcessing =
        true;


    sendButton.disabled = true;
    newChatButton.disabled = true;
    if (window.elenqAccount) window.elenqAccount.busy = true;


    if (welcome) {

        welcome.style.display =
            "none";

    }


    addUserMessage(
        question
    );


    input.value =
        "";


    resizeTextarea();


    const shell =
        addAssistantShell();


    scrollToBottom();


    try {

        await window.elenqAccount?.ready;
        const historyBeforeQuestion =
            await prepareHistory();


        let data = await postJSON("/ask", {
            question,
            history: historyBeforeQuestion.history,
            history_summary: historyBeforeQuestion.summary,
            agreement_target: Number(targetSelect.value),
            route_override: routeSelect.value,
            chat_id: window.elenqAccount?.chatId || null
        });

        window.elenqAccount?.onResponse(data);

        if (
            data.pending_council
        ) {

            updateThinking(

                shell,

                `${data.local_task?.positions?.length ?? 0} independent positions received...`,

                (
                    "Comparing public claims before targeted debate."
                )

            );


            data =
                await continueCouncilUntilFinished(

                    data,
                    shell
                );

        }


        showAssistantResponse(

            shell,
            data

        );

        window.elenqAccount?.onResponse(data);


        conversationHistory.push(

            {
                role:
                    "user",

                content:
                    question
            },

            {
                role:
                    "assistant",

                content:
                    data.final_answer
            }

        );


        saveHistory();


    } catch (error) {

        console.error(
            "ELENQ ERROR:",
            error
        );


        showError(

            shell,

            error.message
            || String(error)

        );


    } finally {

        isProcessing =
            false;


        sendButton.disabled = false;
        newChatButton.disabled = false;
        if (window.elenqAccount) window.elenqAccount.busy = false;


        input.focus();


        scrollToBottom();

    }

}


/* ======================================================
   RESTORE CHAT
   ====================================================== */

function restoreConversation() {

    loadHistory();


    if (
        !conversationHistory.length
    ) {

        return;

    }


    if (welcome) {

        welcome.style.display =
            "none";

    }


    conversationHistory.forEach(
        item => {

            if (
                item.role
                === "user"
            ) {

                addUserMessage(
                    item.content
                );


            } else {

                const wrapper =
                    document.createElement(
                        "div"
                    );


                wrapper.className =
                    "message message-assistant";


                wrapper.innerHTML = `
                    <div class="assistant-card restored-card">

                        <div class="answer markdown-body">
                            ${renderMarkdown(
                                item.content
                            )}
                        </div>

                        <div class="restored-label">
                            Restored conversation
                        </div>

                    </div>
                `;


                messages.appendChild(
                    wrapper
                );

            }

        }
    );


    scrollToBottom();

}


/* ======================================================
   EVENTS
   ====================================================== */

input.addEventListener(
    "input",
    resizeTextarea
);


input.addEventListener(
    "keydown",
    event => {

        if (
            event.key
                === "Enter"

            && !event.shiftKey
            && !event.isComposing
        ) {

            event.preventDefault();

            sendQuestion();

        }

    }
);


sendButton.addEventListener(
    "click",
    sendQuestion
);


exampleButtons.forEach(
    button => {

        button.addEventListener(
            "click",
            () => {

                input.value =
                    button.dataset.question
                    || "";


                resizeTextarea();

                input.focus();

            }
        );

    }
);


newChatButton.addEventListener(
    "click",
    () => {

        if (isProcessing) return;
        window.elenqAccount?.setChat(null);
        conversationHistory =
            [];


        try {
            const key = historyStorageKey();
            if (key) localStorage.removeItem(key);
        }
        catch (_) { /* The in-memory chat can still be cleared. */ }


        messages.innerHTML =
            "";


        if (welcome) {

            welcome.style.display =
                "";

        }


        input.value =
            "";


        resizeTextarea();

        input.focus();

    }
);


if (analysisClose) {

    analysisClose.addEventListener(
        "click",
        closeAnalysis
    );

}


if (analysisOverlay) {

    analysisOverlay.addEventListener(
        "click",
        event => {

            if (
                event.target
                === analysisOverlay
            ) {

                closeAnalysis();

            }

        }
    );

}


document.addEventListener(
    "keydown",
    event => {

        if (
            event.key
            === "Escape"
        ) {

            closeAnalysis();

        }

    }
);


// Saved chat selection and account switching remain explicit UI actions.
window.addEventListener("elenq-load-chat", event => {
    if (isProcessing) return;
    const data = event.detail || {};
    const turns = Array.isArray(data.messages) ? data.messages.filter(item =>
        item && ["user", "assistant"].includes(item.role) && typeof item.content === "string"
    ).slice(-200).map(item => ({role: item.role, content: item.content.slice(0, 50000), result: item.result})) : [];
    conversationHistory = turns.slice(-12).map(item=>({role:item.role,content:item.content.slice(0,7000)}));
    messages.replaceChildren();
    closeAnalysis();
    for (const item of turns) {
        if (item.role === "user") addUserMessage(item.content);
        else {
            if (item.result && typeof item.result === "object") {
                showAssistantResponse(addAssistantShell(), item.result);
                continue;
            }
            const wrapper = document.createElement("div");
            wrapper.className = "message message-assistant";
            wrapper.innerHTML = `<div class="assistant-card restored-card">
                <div class="answer markdown-body">${renderMarkdown(item.content)}</div>
                <div class="restored-label">Saved conversation</div>
            </div>`;
            messages.appendChild(wrapper);
        }
    }
    if (welcome) welcome.style.display = turns.length ? "none" : "";
    window.elenqAccount?.setChat(typeof data.chat_id === "string" ? data.chat_id : null);
    saveHistory();
    input.value = "";
    resizeTextarea();
    scrollToBottom();
});

async function initializeChat() {
    // Deferred account.js runs before DOMContentLoaded. Resolve identity first.
    await window.elenqAccount?.ready;
    if (window.elenqAccount?.restoredChat) {
        window.dispatchEvent(new CustomEvent("elenq-load-chat", {detail: window.elenqAccount.restoredChat}));
        window.elenqAccount.restoredChat=null;
    } else restoreConversation();
    resizeTextarea();
    input.focus();
}

if (document.readyState === "complete") initializeChat();
else document.addEventListener("DOMContentLoaded", initializeChat, {once: true});
