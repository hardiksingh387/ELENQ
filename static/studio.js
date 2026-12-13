/* Image tools and optional local drafting share the existing account and chat UI. */
(() => {
    const dialog = document.getElementById('studioDialog');
    const form = document.getElementById('studioForm');
    const title = document.getElementById('studioTitle');
    const note = document.getElementById('studioNote');
    const prompt = document.getElementById('studioPrompt');
    const submit = document.getElementById('studioSubmit');
    const status = document.getElementById('studioStatus');
    const file = document.getElementById('studioFile');
    const preview = document.getElementById('studioPreview');
    const attachmentFile = document.getElementById('attachmentFile');
    const attachmentPanel = document.getElementById('attachmentPreview');
    const attachmentImage = document.getElementById('attachmentImage');
    const attachmentStatus = document.getElementById('attachmentStatus');
    const attachmentButton = document.getElementById('attachImageButton');
    const composer = document.querySelector('.composer');
    let attachedImage = null, attachmentURL = '';
    const validImage = image => image && ['image/png','image/jpeg','image/webp'].includes(image.type) && image.size > 0 && image.size <= 4*1024*1024;
    function attachmentMessage(text, error=false) {
        attachmentStatus.textContent=text; attachmentStatus.hidden=!text;
        attachmentStatus.classList.toggle('is-error',error);
    }
    function clearAttachment() {
        if(attachmentURL) URL.revokeObjectURL(attachmentURL);
        attachmentURL=''; attachedImage=null; attachmentFile.value='';
        attachmentImage.removeAttribute('src'); attachmentPanel.hidden=true; attachmentMessage('');
        composer.classList.remove('has-attachment');
    }
    function selectAttachment(image) {
        if(busy || isProcessing) return;
        if(!validImage(image)) {attachmentMessage('Choose one PNG, JPEG or WebP image up to 4 MB.',true); return;}
        clearAttachment(); attachedImage=image; attachmentURL=URL.createObjectURL(image);
        attachmentImage.src=attachmentURL; attachmentPanel.hidden=false;
        document.getElementById('attachmentName').textContent=image.name || 'Attached image';
        composer.classList.add('has-attachment'); input.focus();
    }
    attachmentButton.addEventListener('click',()=>{if(!busy && !isProcessing) attachmentFile.click();});
    attachmentFile.addEventListener('change',()=>{if(attachmentFile.files[0]) selectAttachment(attachmentFile.files[0]);});
    document.getElementById('removeAttachment').addEventListener('click',()=>{if(!busy && !isProcessing) clearAttachment();});
    composer.addEventListener('paste',event=>{
        const image=[...(event.clipboardData?.files || [])].find(item=>item.type.startsWith('image/'));
        if(image && !busy && !isProcessing){event.preventDefault();selectAttachment(image);}
    });
    composer.addEventListener('dragover',event=>{
        if([...event.dataTransfer.types].includes('Files') && !busy && !isProcessing){event.preventDefault();composer.classList.add('is-dragging');}
    });
    composer.addEventListener('dragleave',event=>{if(!composer.contains(event.relatedTarget)) composer.classList.remove('is-dragging');});
    composer.addEventListener('drop',event=>{
        composer.classList.remove('is-dragging');
        if(!event.dataTransfer.files.length) return;
        event.preventDefault();
        if(busy || isProcessing) return;
        if(event.dataTransfer.files.length!==1){attachmentMessage('Attach one image at a time.',true);return;}
        selectAttachment(event.dataTransfer.files[0]);
    });
    document.getElementById('newChatButton').addEventListener('click',()=>{if(!isProcessing) clearAttachment();});
    window.addEventListener('elenq-load-chat',()=>{if(!isProcessing) clearAttachment();});
    window.elenqAttachments={hasImage:()=>!!attachedImage,send:sendAttachment};
    let mode = 'analyze', busy = false, previewURL = '', caps = null;
    const sections = [...dialog.querySelectorAll('[data-studio-section]')];
    const setStatus = (text, error = false) => {
        status.textContent = text; status.classList.toggle('is-error', error);
    };
    function localStatus() {
        const state = window.elenqLocalAI.state();
        const labels = {
            ready: 'Browser accelerator ready',
            loading: `Browser model loading · ${Math.round(state.progress*100)}%`,
            idle: 'Cloud analysis active (browser accelerator optional)',
            disabled: 'Cloud analysis active (browser accelerator paused)',
            unsupported: 'Cloud analysis active (WebGPU optional)',
            unavailable: 'Cloud analysis active (browser accelerator off)'
        };
        const trigger = document.getElementById('localStatus');
        const label = labels[state.status] || 'Cloud analysis active';
        trigger.textContent = state.status === 'ready' ? '● Browser accelerator ready' :
            state.status === 'loading' ? '◌ ' + label : '○ ' + label;
        trigger.title = state.message || 'Cloud analysis active. Local browser acceleration is optional.';
        trigger.setAttribute('aria-label', trigger.title);
        const server = caps?.server_ai;
        const serverText=server?.available ? 'Server AI is available for analysis.' : server?.configured ? 'Server AI is configured; remote analysis is the fallback if it is unavailable.' : 'No server-local model is configured. Browser inference can still run when ready; remote fallback uses provider tokens.';
        document.getElementById('localDetail').textContent = (labels[state.status] || '') + '. ' +
            (state.message ? state.message + ' ' : state.stage ? state.stage + '. ' : '') +
            (state.ready ? 'Validated browser analysis can save remote calls. ' : 'Chat and analysis can continue without the browser model. ') + serverText;
        document.getElementById('localProgress').value = state.progress;
        document.getElementById('localEnable').disabled = !state.supported || busy;
    }
    function usageWarning() {
        if(!caps?.usage || !caps?.limits) return '';
        const {usage,limits}=caps;
        if(usage.calls>=limits.calls_per_day || usage.requests>=limits.requests_per_day)
            return 'Your daily usage allowance is exhausted. It resets at 00:00 UTC. Check Account / Chats for usage and plan details.';
        return '';
    }
    async function capabilities() {
        await window.elenqAccount?.ready;
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 10000);
        try {
            const response = await fetch('/api/v1/capabilities',{credentials:'same-origin',signal:controller.signal});
            const data = await response.json();
            if (!response.ok || !data.success) throw new Error();
            caps = data;
            const usage=data.usage,limits=data.limits;
            document.getElementById('usageStatus').textContent=usage && limits ? `${usage.calls}/${limits.calls_per_day} provider calls today` : '';
            localStatus();
            document.getElementById('webStatus').textContent = !data.web_search.enabled ? 'Web search disabled' :
                data.web_search.available ? 'Web search enabled · public links readable' : 'Public links readable · search awaiting provider';
        } catch (_) { document.getElementById('webStatus').textContent = 'Web status unavailable'; }
        finally { clearTimeout(timer); }
    }
    function resetFile() {
        if (previewURL) URL.revokeObjectURL(previewURL);
        previewURL = ''; file.value = ''; preview.removeAttribute('src'); preview.hidden = true;
    }
    function open(next) {
        if (busy || isProcessing || window.elenqAccount?.busy) return;
        mode = next; resetFile(); setStatus(''); prompt.value = ''; document.getElementById('studioConsent').checked = false;
        document.getElementById('seoOutput').hidden = true;
        sections.forEach(section => { section.hidden = !section.dataset.studioSection.split(' ').includes(mode); });
        const copy = {
            analyze:['Understand an image','Upload a PNG, JPEG or WebP, up to 4 MB. Your image and question are sent to a healthy configured Gemini, Mistral or catalog-confirmed OpenRouter vision model only when you submit. Uploaded images are not stored. Provider credits may be required.','Analyze image','What would you like to understand about this image?'],
            generate:['Create an image','Describe the scene, style and details. Gemini generates one image, saved privately with your chat for 30 days. Download it to keep a copy.','Generate image','Describe the image you want to create…'],
            seo:['Draft search metadata','Draft a page title and description from your public page copy. Uses your local model when ready, with a simple excerpt fallback. Nothing is published or sent to a provider.','Create draft','Paste public page copy (40–4000 characters)…'],
            local:['Local acceleration','Optional WebGPU assists with history compression and Council analysis. Downloads a model to this browser; a compatible device and network access are required. Routing works on the server and does not depend on WebGPU.','','']
        }[mode];
        title.textContent=copy[0]; note.textContent=copy[1]; submit.textContent=copy[2]; prompt.placeholder=copy[3];
        submit.hidden=mode==='local'; prompt.required=mode!=='local';
        file.required=mode==='analyze'; localStatus(); dialog.showModal();
        if (caps && ['analyze','generate'].includes(mode) && !caps.media[mode]?.available)
            setStatus('Image provider is unconfigured or cooling down. Check your provider connections in Account / Chats.');
        if(['analyze','generate'].includes(mode) && usageWarning()) setStatus(usageWarning(),true);
        (mode==='local' ? document.getElementById('localEnable') : prompt).focus();
    }
    document.querySelectorAll('[data-studio]').forEach(button => button.addEventListener('click',() => open(button.dataset.studio)));
    document.getElementById('studioClose').onclick=()=>dialog.close();
    // A queued close event may arrive after another tool has already reopened.
    dialog.addEventListener('close',()=>{if(!busy && !dialog.open)resetFile();});
    file.addEventListener('change',()=>{
        if(previewURL)URL.revokeObjectURL(previewURL); previewURL=''; preview.hidden=true; preview.removeAttribute('src');
        const image=file.files[0]; if(!image)return;
        if(!['image/png','image/jpeg','image/webp'].includes(image.type)||image.size>4*1024*1024){resetFile();setStatus('Choose a PNG, JPEG or WebP image up to 4 MB.',true);return;}
        previewURL=URL.createObjectURL(image);preview.src=previewURL;preview.hidden=false;setStatus('');
    });
    for (const enabled of [true,false]) document.getElementById(enabled?'localEnable':'localDisable').onclick=()=>{
        try {localStorage.setItem('elenq_local_ai_enabled',String(enabled));}catch(_){}
        window.elenqLocalAI[enabled?'enable':'disable']();localStatus();
    };
    window.addEventListener('elenq-local-status',localStatus);
    const excerpt=(text,limit)=>{
        const clean=text.replace(/\s+/g,' ').trim();if(clean.length<=limit)return clean;
        return clean.slice(0,limit-1).replace(/\s+\S*$/,'').trim()+'…';
    };
    async function imageData(image) {
        return new Promise((resolve,reject)=>{
            const reader=new FileReader();reader.onerror=()=>reject(new Error('The image could not be read.'));
            reader.onload=()=>resolve({mime_type:image.type,data:String(reader.result).split(',')[1]});reader.readAsDataURL(image);
        });
    }
    async function sendAttachment(question) {
        if(!attachedImage || busy || isProcessing || window.elenqAccount?.busy) return;
        const text=(question || '').trim() || 'Describe this image.';
        if(text.length>4000){attachmentMessage('Use at most 4,000 characters for an image question.',true);return;}
        const selected=attachedImage, originalLabel=sendButton.innerHTML, originalInput=input.value;
        busy=true; isProcessing=true;
        sendButton.disabled=true; newChatButton.disabled=true; attachmentButton.disabled=true;
        document.getElementById('removeAttachment').disabled=true;
        if(window.elenqAccount) window.elenqAccount.busy=true;
        sendButton.textContent='Analyzing…'; attachmentMessage('Analyzing your image…');
        try {
            await window.elenqAccount?.ready;
            const result=await postJSON('/api/v1/media/analyze',{prompt:text,image:await imageData(selected),chat_id:window.elenqAccount?.chatId||null},55000);
            window.elenqAccount?.onResponse(result);
            if(welcome) welcome.style.display='none';
            addUserMessage('Image analysis: '+text); showAssistantResponse(addAssistantShell(),result);
            conversationHistory.push({role:'user',content:'Image analysis: '+text},{role:'assistant',content:result.final_answer});
            conversationHistory=conversationHistory.slice(-12);saveHistory();scrollToBottom();
            if(!result.incomplete && result.status!=='unavailable') {clearAttachment();if(input.value===originalInput)input.value='';resizeTextarea();}
            else attachmentMessage('The provider could not complete the analysis. Your attachment is kept so you can retry.',true);
        } catch(error) {
            attachmentMessage(error.name==='AbortError'?'Image analysis timed out. Check saved chats before retrying; the provider may have completed it.':error.message || 'Image analysis failed. Your attachment is kept for retry.',true);
        } finally {
            busy=false;isProcessing=false;if(window.elenqAccount) window.elenqAccount.busy=false;
            sendButton.disabled=false;newChatButton.disabled=false;attachmentButton.disabled=false;
            document.getElementById('removeAttachment').disabled=false;
            sendButton.innerHTML=originalLabel;localStatus();capabilities();
        }
    }
    form.addEventListener('submit',async event=>{
        event.preventDefault(); if(busy || isProcessing)return;
        const text=prompt.value.trim();if(!text)return;
        if(mode==='seo' && text.length<40){setStatus('Add at least 40 characters of page copy.',true);return;}
        if(mode==='generate' && !document.getElementById('studioConsent').checked){setStatus('Confirm possible provider charges before generating.',true);return;}
        if(mode==='analyze' && !file.files[0]){setStatus('Choose an image first.',true);return;}
        busy=true;submit.disabled=true;document.getElementById('studioClose').disabled=true;
        isProcessing=true;if(window.elenqAccount)window.elenqAccount.busy=true;
        setStatus(mode==='seo'?'Preparing your draft…':'Working with the image provider…');
        try {
            if(mode==='seo') {
                let draft=null,local=false,localReason="Local model is not ready.";
                if(window.elenqLocalAI.state().ready){try{draft=await window.elenqLocalAI.seo(text);local=true;}catch(error){localReason=error.message || "Local output was not usable.";}}
                if(!draft)draft={title:excerpt(text,60),description:excerpt(text,160)};
                // Both paths render as text, never HTML. Local output remains a draft.
                document.getElementById('seoTitle').value=draft.title;
                document.getElementById('seoDescription').value=draft.description;
                document.getElementById('seoOutput').hidden=false;
                setStatus(`${local?'Local AI draft':'Excerpt draft · '+localReason} · ${draft.title.length}/60 title · ${draft.description.length}/160 description. Review before publishing.`);
            } else {
                await window.elenqAccount?.ready;
                const payload={prompt:text,chat_id:window.elenqAccount?.chatId||null};
                if(mode==='analyze')payload.image=await imageData(file.files[0]);else payload.confirmed=true;
                const result=await postJSON('/api/v1/media/'+mode,payload,mode==='analyze'?55000:100000);
                window.elenqAccount?.onResponse(result);
                addUserMessage((mode==='analyze'?'Image analysis: ':'Image generation: ')+text);
                showAssistantResponse(addAssistantShell(),result);
                conversationHistory.push({role:'user',content:text},{role:'assistant',content:result.final_answer});
                conversationHistory=conversationHistory.slice(-12);saveHistory();scrollToBottom();dialog.close();
            }
        } catch(error) {setStatus(error.name==='AbortError'?'Request timed out. Check saved chats before trying again; the provider may already have completed it.':error.message||'The tool could not complete this request.',true);}
        finally {
            busy=false;isProcessing=false;if(window.elenqAccount)window.elenqAccount.busy=false;
            submit.disabled=false;document.getElementById('studioClose').disabled=false;
            if(!dialog.open)resetFile();localStatus();if(mode!=='seo')capabilities();
        }
    });
    dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault();});
    const mobileToolsToggle = document.getElementById('mobileToolsToggle');
    function closeToolsMenu() {
        if (!composer) return;
        composer.classList.remove('tools-open');
        if (mobileToolsToggle) {
            mobileToolsToggle.setAttribute('aria-expanded', 'false');
            mobileToolsToggle.textContent = '+';
        }
    }
    if (mobileToolsToggle) {
        mobileToolsToggle.addEventListener('click', event => {
            event.stopPropagation();
            if (!composer) return;
            const open = composer.classList.toggle('tools-open');
            mobileToolsToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
            mobileToolsToggle.textContent = open ? '×' : '+';
        });
        document.querySelectorAll('.tool-row .tool-button').forEach(btn => {
            btn.addEventListener('click', () => closeToolsMenu());
        });
        document.addEventListener('click', event => {
            if (composer && composer.classList.contains('tools-open') && !composer.contains(event.target)) {
                closeToolsMenu();
            }
        });
    }
    localStatus();capabilities();
    window.addEventListener('elenq-load-chat',()=>capabilities());
    window.addEventListener('elenq-response',()=>capabilities());
})();
