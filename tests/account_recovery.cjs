const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
// Execute the real initialization code, with deterministic storage and HTTP fakes.
module.exports=async function checkAccountRecovery() {
    const source=fs.readFileSync(path.join(__dirname,'..','static','account.js'),'utf8');
    const init=source.slice(0,source.indexOf('    function element('))+'\n})();';
    const results=[];
    async function boot({saved={},tab={},user='alice',fail=0}={}) {
        const persistent=new Map(Object.entries(saved)), session=new Map(Object.entries(tab)), calls=[];
        const storage=map=>({getItem:key=>map.get(key)||null,setItem:(key,value)=>map.set(key,value),removeItem:key=>map.delete(key)});
        const context=vm.createContext({window:{dispatchEvent(){}}, document:{querySelector:()=>({content:'csrf'})},
            localStorage:storage(persistent),sessionStorage:storage(session),AbortController,setTimeout,clearTimeout,
            CustomEvent:class{}, fetch:async(url)=>{
                calls.push(url);
                if(url==='/api/session')return {ok:true,json:async()=>({success:true,user:{id:user}})};
                return {ok:!fail,status:fail||200,json:async()=>fail?{success:false,message:'Unavailable'}:
                    {success:true,chat_id:url.split('/').pop(),messages:[{role:'assistant',content:'Answer',result:{route:'Council',agreement:85,council_analysis:{quorum:3}}}]}};
            }});
        vm.runInContext(init,context);
        const account=context.window.elenqAccount;
        await account.ready;
        return {account,persistent,session,calls};
    }
    let run=await boot({saved:{'elenq_active_chat:alice':'saved-chat'}});
    assert.equal(run.account.chatId,'saved-chat');
    assert.equal(run.account.restoredChat.messages[0].result.council_analysis.quorum,3);
    results.push('browser restart restores server-owned analysis reports');
    run=await boot({saved:{'elenq_active_chat:bob':'private-chat'}});
    assert.equal(run.calls.length,1);assert.equal(run.account.chatId,null);
    results.push('saved chat pointers are isolated by account');
    run=await boot({saved:{'elenq_active_chat:alice':'last-tab'},tab:{'elenq_active_chat:alice':'current-tab'}});
    assert.equal(run.account.chatId,'current-tab');results.push('current tab takes precedence over last browser chat');
    run=await boot({saved:{'elenq_active_chat:alice':'saved-chat'},fail:503});
    assert.equal(run.persistent.get('elenq_active_chat:alice'),'saved-chat');results.push('temporary restore failure preserves saved pointer');
    for(const status of [403,404]) {
        run=await boot({saved:{'elenq_active_chat:alice':'deleted-chat'},fail:status});
        assert.equal(run.persistent.has('elenq_active_chat:alice'),false);
    }
    results.push('deleted or forbidden chats clear stale pointers');
    run=await boot();run.account.onResponse({chat_id:'new-chat'});
    assert.equal(run.persistent.get('elenq_active_chat:alice'),'new-chat');
    run.account.setChat(null);
    assert.equal(run.session.size,0);assert.equal(run.persistent.size,0);
    results.push('new chat clears persisted selection without deleting conversations');
    return results;
};
