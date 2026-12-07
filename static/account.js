/* Account/settings controls are separate from the existing conversation renderer. */
(() => {
    const meta = document.querySelector('meta[name="elenq-csrf-token"]');
    const state = { chatId: null, session: null, busy: false,
        setChat(id) {
            this.chatId=id || null;
            try {
                const key='elenq_active_chat:'+this.session?.user?.id;
                if (id) sessionStorage.setItem(key,id); else sessionStorage.removeItem(key);
                // Persist only the owner-scoped opaque ID; the server restores reports.
                try {
                    if (id) localStorage.setItem(key,id); else localStorage.removeItem(key);
                } catch (_) { /* Session storage still supports reload. */ }
            } catch (_) { /* Server history remains available from settings. */ }
        },
        onResponse(data) { if(data.chat_id) this.setChat(data.chat_id); window.dispatchEvent(new CustomEvent("elenq-response")); }
    };
    window.elenqAccount = state;
    async function api(path, options = {}) {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 15000);
        try {
            const response = await fetch(path, {credentials: 'same-origin', ...options,
                headers: {'Content-Type': 'application/json', 'X-ELENQ-CSRF': meta?.content || '', ...(options.headers || {})}, signal: controller.signal});
            const data = await response.json();
            if (!response.ok || !data.success) {
                const error = new Error(data.message || 'Request failed.');
                error.status = response.status;
                throw error;
            }
            if (data.csrf_token && meta) meta.content = data.csrf_token;
            return data;
        } finally { clearTimeout(timer); }
    }
    state.ready = api('/api/session').then(async data => {
        state.session = data;
        try {
            const key='elenq_active_chat:'+data.user.id;
            let id=sessionStorage.getItem(key);
            if (!id) { try { id=localStorage.getItem(key); } catch (_) {} }
            if (id) { state.restoredChat=await api('/api/chats/'+encodeURIComponent(id));state.setChat(id); }
        } catch (error) {
            // A temporary connection failure must not erase the saved chat pointer.
            if ([400,401,403,404].includes(error.status)) state.setChat(null);
        }
    }).catch(() => {});
    function element(tag, text, className) {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        if (className) node.className = className;
        return node;
    }
    const overlay = element('div', undefined, 'account-overlay');
    overlay.hidden = true;
    const panel = element('section', undefined, 'account-panel');
    panel.setAttribute('role','dialog'); panel.setAttribute('aria-modal','true'); panel.setAttribute('aria-label','Account and settings');
    const heading = element('div', undefined, 'account-heading');
    heading.append(element('h2','ELENQ account & settings'));
    const close = element('button','Close','ghost-button'); close.onclick = () => { overlay.hidden = true; };
    heading.append(close); panel.append(heading);
    const content = element('div'); panel.append(content); overlay.append(panel); document.body.append(overlay);
    overlay.onclick = event => { if(event.target === overlay) overlay.hidden = true; };
    document.addEventListener('keydown',event => { if(event.key === 'Escape') overlay.hidden = true; });
    const launch = element('button','Account / Chats','ghost-button');
    document.querySelector('.top-actions')?.prepend(launch);
    launch.onclick = () => { overlay.hidden = false; render(); };
    function message(text, failure=false) {
        const node = element('p',text,failure ? 'account-error' : 'account-status');
        content.prepend(node);
    }
    function button(label, action) {
        const node = element('button',label,'ghost-button');
        node.type = 'button';
        node.onclick = async () => {
            node.disabled = true;
            try { if(state.busy) throw new Error('Wait for the current answer before changing chats or settings.'); await action(); } catch(error) { message(error.message || 'Operation failed.',true); }
            finally { node.disabled = false; }
        };
        return node;
    }
    function field(form,label,type='text',maxLength=254) {
        const wrap = element('label',label,'account-field');
        const input = element('input'); input.type=type; input.maxLength=maxLength;
        input.autocomplete = type==='password' ? 'current-password' : type==='email' ? 'email' : 'off';
        wrap.append(input); form.append(wrap); return input;
    }
    async function switchAccount(data) {
        state.session=data; state.setChat(null);state.restoredChat=null;
        window.dispatchEvent(new CustomEvent('elenq-load-chat',{detail:{chat_id:null,messages:[]}}));
        await render();
    }
    async function loadChat(id) {
        const data = await api('/api/chats/'+encodeURIComponent(id)); state.setChat(id);
        window.dispatchEvent(new CustomEvent('elenq-load-chat',{detail:data})); overlay.hidden=true;
    }
    async function render() {
        content.replaceChildren();
        try {
            state.session = await api('/api/session');
            const data=state.session, user=data.user;
            content.append(element('p',user.email || 'Guest session · stored on this server'));
            content.append(element('p',`Plan: ${user.plan} · Today: ${data.usage.requests}/${data.limits.requests_per_day} requests, ${data.usage.calls}/${data.limits.calls_per_day} model calls (UTC).`));
            if(user.plan === 'guest') {
                const form=element('form');
                const email=field(form,'Email','email'), password=field(form,'Password (12–128 characters)','password',128);
                form.onsubmit=event=>event.preventDefault();
                const authenticate=async path=>{
                    const result=await api(path,{method:'POST',body:JSON.stringify({email:email.value,password:password.value})});
                    password.value=''; await switchAccount(result);
                };
                form.append(button('Sign in',()=>authenticate('/api/auth/login')),
                    button('Create account',()=>authenticate('/api/auth/register')));
                content.append(form);
                content.append(element('p','Creating an account keeps chats from this guest session. Email verification and password recovery require a configured mail service.','account-note'));
            } else {
                content.append(button('Sign out',async()=>switchAccount(await api('/api/auth/logout',{method:'POST',body:'{}'}))));
                const providers=await api('/api/settings/providers');
                content.append(element('h3','Provider connections'));
                content.append(element('p',providers.byok_available ? 'Your keys are encrypted on the server. Saved keys are never returned to this page.' : 'The server needs ELENQ_CREDENTIAL_KEY before provider keys can be stored.','account-note'));
                for(const name of ['openrouter','groq','gemini','mistral']) {
                    const row=element('div',undefined,'account-provider');
                    const connected=providers.connections.some(x=>x.provider===name);
                    row.append(element('strong',name+(connected?' · personal connection':'')));
                    const key=field(row,'New API key','password',512); key.autocomplete='new-password';
                    row.append(button('Save connection',async()=>{
                        try { await api('/api/settings/providers/'+name,{method:'PUT',body:JSON.stringify({api_key:key.value})}); }
                        finally { key.value=''; }
                        await render();
                    }),button('Remove connection',async()=>{await api('/api/settings/providers/'+name,{method:'DELETE'});await render();}));
                    content.append(row);
                }
                content.append(element('p','OAuth is not configured. API-key connections are available; shared server providers may be used when allowed by your plan.','account-note'));
                content.append(element('h3','API access for your clients'));
                const tokenData=await api('/api/settings/tokens');
                for(const token of tokenData.tokens) {
                    const row=element('div',undefined,'account-row');
                    row.append(element('span',token.label+' · expires '+new Date(token.expires*1000).toLocaleDateString()),button('Revoke',async()=>{
                        await api('/api/settings/tokens/'+encodeURIComponent(token.id),{method:'DELETE'});await render();
                    })); content.append(row);
                }
                content.append(button('Create 90-day client token',async()=>{
                    const result=await api('/api/settings/tokens',{method:'POST',body:JSON.stringify({label:'Personal client'})});
                    const output=element('textarea'); output.readOnly=true; output.value=result.token;
                    content.prepend(output); message('Copy this token now. It is displayed only once. Keep it private.');
                }));
            }
            content.append(element('h3','Saved chats'));
            const chats=await api('/api/chats');
            if(!chats.chats.length) content.append(element('p','No server chats yet.'));
            for(const chat of chats.chats) {
                const row=element('div',undefined,'account-row');
                row.append(button(chat.title,()=>loadChat(chat.id)),button('Delete',async()=>{
                    if(!window.confirm('Delete this saved chat permanently?')) return;
                    await api('/api/chats/'+encodeURIComponent(chat.id),{method:'DELETE'});
                    if(state.chatId===chat.id) {state.setChat(null);window.dispatchEvent(new CustomEvent('elenq-load-chat',{detail:{messages:[]}}));}
                    await render();
                })); content.append(row);
            }
            content.append(button('Import existing local chat',async()=>{
                let history=[];
                try { history=JSON.parse(localStorage.getItem('elenq_conversation_v6')||'[]'); } catch(_) {}
                if(!Array.isArray(history)||!history.length) throw new Error('No existing local conversation was found.');
                history=history.filter(x=>x&&['user','assistant'].includes(x.role)&&typeof x.content==='string').slice(-12).map(x=>({role:x.role,content:x.content.slice(0,7000)}));
                const result=await api('/api/chats/import',{method:'POST',body:JSON.stringify({history})}); await loadChat(result.chat_id);
            }));
            content.append(button('Refresh diagnostics',async()=>{
                const result=await api('/api/diagnostics');
                const status=element('div',undefined,'account-provider');
                status.append(element('h3','Service status'),element('p','Database: '+result.database),
                    element('p','Web evidence: '+(result.web_search_enabled ? 'enabled · public search needs no AI quota; provider verification may use credits' : 'disabled on this server')));
                for (const [name, health] of Object.entries(result.providers || {})) {
                    status.append(element('p',name+': '+(!health.enabled ? 'not connected' : health.available ? 'ready' : 'temporarily unavailable')
                        +(health.reason ? ' · '+health.reason.replaceAll('_',' ') : '')));
                }
                for (const model of result.models || []) {
                    status.append(element('p',model.model+': '+(!model.observed ? 'not yet tested' : model.available ? 'available' : 'cooling down')
                        +(model.cooldown_seconds ? ' · '+model.cooldown_seconds+' s' : ''),'account-note'));
                }
                content.append(status);
            }));
        } catch(error) { message(error.message || 'Settings unavailable.',true); }
    }
})();
