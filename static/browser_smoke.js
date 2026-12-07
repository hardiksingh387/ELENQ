// Optional manual smoke checks; never loaded by index.html and no real API calls.
// Browser console: await import('/static/browser_smoke.js').then(m => m.runBrowserSmoke())
export async function runBrowserSmoke() {
    if (isProcessing) throw new Error("Wait for the current response before running smoke checks.");
    await window.elenqAccount?.ready;
    const results = [];
    function check(name, condition) {
        results.push({check: name, passed: Boolean(condition)});
        if (!condition) throw new Error("Smoke check failed: " + name);
    }
    const selectionKey = 'elenq_active_chat:' + window.elenqAccount?.session?.user?.id;
    const savedSelection = localStorage.getItem(selectionKey);
    const savedTabSelection = sessionStorage.getItem(selectionKey);
    const snapshot = {
        fetch: window.fetch,
        history: conversationHistory,
        value: input.value,
        route: routeSelect.value,
        welcomeStyle: welcome.style.display,
        localReady: localAI.ready,
        localFailed: localAI.failed,
        chatId: window.elenqAccount?.chatId,
        historyKey: historyStorageKey(),
        savedHistory: historyStorageKey() ? localStorage.getItem(historyStorageKey()) : null
    };
    const oldMessages = [...messages.childNodes];
    const calls = [];
    const finalResponse = {
        success: true, pending_council: false, route: "Direct",
        final_answer: "Smoke response completed.", models_used: [{role: "Direct response", model: "mock:model"}],
        decision_trail: ["Mock request"], evidence_status: "Not required", time: 0
    };
    async function idle() {
        const until = Date.now() + 2000;
        while (isProcessing && Date.now() < until) await new Promise(resolve => setTimeout(resolve, 10));
        check("Send finishes within smoke-test budget", !isProcessing);
    }
    try {
        check("App initialized", typeof sendQuestion === "function" && Boolean(input && sendButton));
        check("CSRF metadata exists", Boolean(document.querySelector('meta[name="elenq-csrf-token"]')?.content));
        const rendered = document.createElement("div");
        rendered.innerHTML = renderMarkdown('<img src=x onerror="window.ELENQ_XSS=1"><script>window.ELENQ_XSS=1</script>'
            + '\n[Bad](javascript:alert(1))\n[Reference](https://example.com)');
        check("Model HTML cannot add active elements", !rendered.querySelector("script,img,iframe,svg,form"));
        check("Unsafe links removed", [...rendered.querySelectorAll("a")].every(a =>
            !a.hasAttribute("href") || (/^https?:/.test(a.href) && a.rel.includes("noopener") && a.rel.includes("noreferrer"))));
        rendered.innerHTML = renderStats({council_analysis: {evidence_status: '<img src=x onerror="alert(1)">'}});
        check("Evidence status is escaped", !rendered.querySelector("img"));
        rendered.innerHTML = renderStats({evidence_required:false,council_analysis:{evidence_status:"Unavailable"}});
        check("Council Analysis shows evidence Not required", rendered.querySelectorAll(".stat-card")[1].querySelector("strong").textContent.trim() === "Not required");
        rendered.innerHTML = renderStats({route:"Deep Verify",evidence_required:true,evidence_status:"Unavailable",council_analysis:{}});
        check("Required evidence failure stays Unavailable", rendered.querySelectorAll(".stat-card")[1].querySelector("strong").textContent.trim() === "Unavailable");
        check("Fallback escapes raw HTML", escapeHTML("<script>x</script>").includes("&lt;script&gt;"));
        conversationHistory = [];
        routeSelect.value = "Direct";
        window.fetch = async (url, options) => {
            calls.push({url, options, body: JSON.parse(options.body)});
            return {ok: true, json: async () => finalResponse};
        };
        input.value = "Examine button smoke";
        sendButton.click();
        await idle();
        check("Examine sends one request", calls.length === 1 && calls[0].url === "/ask");
        check("CSRF sent with POST", Boolean(calls[0].options.headers["X-ELENQ-CSRF"]));
        input.value = "Enter key smoke";
        input.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
        await idle();
        check("Enter sends one request", calls.length === 2);
        input.value = "Shift Enter smoke";
        input.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", shiftKey: true, bubbles: true, cancelable: true}));
        check("Shift Enter does not send", calls.length === 2);
        const sampleCouncil = {...finalResponse, route: "Council", council_analysis: {
            quorum: 2, expected_quorum: 3, rounds: [], initial_context: {positions: [
                {member_id: "A", provider: "mock", model: "one", answer: "Opening position."}
            ]}, remaining_disagreements: []
        }};
        rendered.innerHTML = responseActionsHTML(sampleCouncil);
        check("All four controls preserved", rendered.querySelectorAll("button[data-panel]").length === 4);
        check("Degraded quorum visible", metadataHTML(sampleCouncil).includes("degraded"));
        check("One-model fallback explicitly says debate unavailable", metadataHTML({...sampleCouncil,council_analysis:{quorum:1,expected_quorum:3,challenge_completed:false}}).includes("Debate unavailable: fewer than 2 models"));
        check("Completed debate explicitly identified", metadataHTML({...sampleCouncil,council_analysis:{quorum:2,expected_quorum:3,challenge_completed:true}}).includes("Cross-model debate completed"));
        check("Opening positions visible without debate rounds", renderBeforeDebate(sampleCouncil).includes("Opening position."));
        localAI.ready = false;
        localAI.failed = true;
        const shell = addAssistantShell();
        window.fetch = async (url, options) => {
            calls.push({url, options, body: JSON.parse(options.body)});
            return {ok: true, json: async () => sampleCouncil};
        };
        await continueCouncilUntilFinished({pending_council: true, council_token: "mock-stage-token", local_task: {}}, shell);
        const last = calls[calls.length - 1];
        check("WebGPU failure continues remotely", last.url === "/council/continue" && last.body.local_analysis === null);
        check("Only opaque state token sent", last.body.council_token === "mock-stage-token" && !("council_state" in last.body));
        // Use the real message layout: long copied URLs/code must not widen chat.
        addUserMessage('https://example.com/' + 'x'.repeat(600));
        const wideShell = addAssistantShell();
        showAssistantResponse(wideShell, {...finalResponse, final_answer:
            '```text\n' + 'unbroken_token_'.repeat(100) + '\n```\n\n'
            + '| Field | Value |\n| --- | --- |\n| URL | https://example.com/' + 'y'.repeat(600) + ' |'});
        const conversation = document.querySelector('.conversation');
        check('Long URLs and code do not widen conversation', conversation.scrollWidth <= conversation.clientWidth + 1);
        check('Message cards stay within the viewport', [...messages.querySelectorAll('.assistant-card,.user-bubble')].every(
            element => element.getBoundingClientRect().right <= document.documentElement.clientWidth + 1));
        check('Long code wraps without a horizontal scrollbar', [...messages.querySelectorAll('pre')].every(
            element => element.scrollWidth <= element.clientWidth + 1));
        const wideCouncil = {...sampleCouncil,
            decision_trail:['Provider ' + 'long_model_name_'.repeat(60)],
            models_used:[{role:'Council member',model:'provider/' + 'long_model_name_'.repeat(60)}]};
        for (const mode of ['debate','trail','evidence','overview']) {
            openPanel(wideCouncil,mode);
            check(mode + ' panel stays within its viewport',
                analysisBody.scrollWidth <= analysisBody.clientWidth + 1);
            closeAnalysis();
        }
        window.dispatchEvent(new CustomEvent('elenq-load-chat', {detail:{chat_id:'offline-saved-chat',messages:[
            {role:'user',content:'Saved Council question'},
            {role:'assistant',content:sampleCouncil.final_answer,result:sampleCouncil}
        ]}}));
        check('Restored server chat retains all four analysis controls', messages.querySelectorAll('button[data-panel]').length === 4);
        messages.querySelector('button[data-panel="debate"]').click();
        check('Restored debate opens its saved positions', analysisBody.textContent.includes('Opening position.'));
        closeAnalysis();
        console.table(results);
        return results;
    } finally {
        window.fetch = snapshot.fetch;
        conversationHistory = snapshot.history;
        input.value = snapshot.value;
        routeSelect.value = snapshot.route;
        welcome.style.display = snapshot.welcomeStyle;
        localAI.ready = snapshot.localReady;
        localAI.failed = snapshot.localFailed;
        if (window.elenqAccount) window.elenqAccount.chatId = snapshot.chatId;
        messages.replaceChildren(...oldMessages);
        try {
            if (savedSelection === null) localStorage.removeItem(selectionKey);
            else localStorage.setItem(selectionKey, savedSelection);
            if (savedTabSelection === null) sessionStorage.removeItem(selectionKey);
            else sessionStorage.setItem(selectionKey, savedTabSelection);
            if (snapshot.historyKey) {
                if (snapshot.savedHistory === null) localStorage.removeItem(snapshot.historyKey);
                else localStorage.setItem(snapshot.historyKey, snapshot.savedHistory);
            }
        } catch (_) { /* Browser may disable persistent storage. */ }
        resizeTextarea();
    }
}
