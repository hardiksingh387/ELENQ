const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const staticFile=name=>path.join(__dirname,'..','static',name);
const assert=require('node:assert/strict');
const results=[];
const workerSource=fs.readFileSync(staticFile('local_ai_worker.js'),'utf8').replace(/^import[^\n]+\n/,'');
const worker=vm.createContext({self:{postMessage(){},navigator:{gpu:{}}},webllm:{},console});
vm.runInContext(workerSource,worker);
const positions=[
 {member_id:'A',answer:'Python offers readable syntax and rapid prototyping for small teams.'},
 {member_id:'B',answer:'Python offers readable syntax and rapid prototyping for small teams, with runtime tradeoffs.'}
];
const valid={claims:[{id:'C1',claim:'Python offers readable syntax and rapid prototyping',importance:4,agreement_level:'mostly_same',positions:positions.map(p=>({model:p.member_id,position:'Python offers readable syntax.',source_quote:'Python offers readable syntax and rapid prototyping'}))}]};
assert.equal(worker.validateLocalAnalysis(valid,positions),valid); results.push('valid grounded classifications accepted');
for(const [name,edit] of [
 ['placeholder schema text',x=>x.claims[0].claim='one atomic claim'],
 ['unknown member',x=>x.claims[0].positions[0].model='D'],
 ['missing member',x=>x.claims[0].positions.pop()],
 ['duplicate member',x=>x.claims[0].positions[1].model='A'],
 ['forged quote',x=>x.claims[0].positions[0].source_quote='This model never said this phrase.'],
 ['arbitrary numeric score',x=>{delete x.claims[0].agreement_level; x.claims[0].agreement_percent=95;}]
]) {
 const bad=JSON.parse(JSON.stringify(valid)); edit(bad);
 assert.throws(()=>worker.validateLocalAnalysis(bad,positions)); results.push(name+' rejected');
}
assert.throws(()=>worker.extractJSON('Extra instruction '+JSON.stringify(valid))); results.push('extra JSON prose rejected');
const appSource=fs.readFileSync(staticFile('app.js'),'utf8');
const start=appSource.indexOf('class LocalAIClient {');
const end=appSource.indexOf('const localAI =',start);
const app=vm.createContext({navigator:{gpu:{}},Worker:class{},console,setTimeout,clearTimeout,Map,Promise,Error,Number,Date});
vm.runInContext(appSource.slice(start,end)+'\nglobalThis.Client=LocalAIClient;',app);
// Exercise the real Council Analysis renderer, including legacy nested status.
// Real DOM escaping is covered by browser_smoke; these inputs are trusted fixtures.
app.escapeHTML=value=>String(value ?? '');
vm.runInContext(appSource.slice(appSource.indexOf('function evidenceConfidenceLabel('),appSource.indexOf('function renderOverview(')),app);
for(const [name,data,expected] of [
 ['unrequested evidence ignores nested unavailable',{evidence_required:false,council_analysis:{evidence_status:'Unavailable',evidence_confidence:85}},'Not required'],
 ['legacy root not-required status wins',{evidence_status:'Not required',council_analysis:{evidence_status:'Unavailable'}},'Not required'],
 ['required failed evidence remains unavailable',{route:'Deep Verify',evidence_required:true,evidence_status:'Unavailable'},'Unavailable'],
 ['checked zero source support remains numeric',{evidence_required:true,evidence_status:'Checked',evidence_confidence:0},'0%']
]) {assert.equal(app.evidenceConfidenceLabel(data),expected);results.push(name);}
assert.match(app.renderStats({evidence_required:false,council_analysis:{evidence_status:'Unavailable'}}),/Evidence Confidence[\s\S]*?<strong>\s*Not required\s*<\/strong>/);
results.push('Council Analysis renders Not required');
const localStats=app.renderStats({council_analysis:{local_analysis_count:1,server_analysis_count:2,remote_analysis_count:3}});
assert.match(localStats,/Local Analysis[\s\S]*?<strong>\s*3\s*<\/strong>/);
assert.match(localStats,/Browser 1 · Server 2 · Remote\s*3/);
results.push('analysis counts distinguish browser, server-local and remote runs');
vm.runInContext(appSource.slice(appSource.indexOf('function renderClaimPositions('),appSource.indexOf('function renderEvidenceSection(')),app);
const unresolvedHTML=app.renderDebate({council_analysis:{final_agreement:100,unmapped_challenges:[{member_id:'A',addresses_model:'B',response:'Institutional influence lacks current evidence.',new_position:'The claim remains unverified.'}]}});
assert.match(unresolvedHTML,/Unclassified public challenge/);
assert.match(unresolvedHTML,/Institutional influence lacks current evidence/);
assert.doesNotMatch(unresolvedHTML,/No material residual disagreement recorded/);
results.push('unmapped dissent remains visible despite unanimous classified claims');

vm.runInContext(appSource.slice(appSource.indexOf('function metadataHTML('), appSource.indexOf('function metadataHTML(')+appSource.slice(appSource.indexOf('function metadataHTML(')).indexOf('\nfunction ',1)), app);
const oldScore=app.metadataHTML({route:'Deep Verify',agreement:100,agreement_target:85,agreement_gap:0,council_analysis:{final_state_from_best:true,unmapped_challenges:[{}]}});
assert.match(oldScore,/Best measured agreement/);
assert.doesNotMatch(oldScore,/Remaining/);
results.push('historical agreement never hides unclassified dissent behind zero remaining');

(async()=>{
 const five=Array.from({length:5},(_,i)=>({...positions[0],member_id:String.fromCharCode(65+i),model:'test/model-'+i}));
 const fiveResult=JSON.parse(JSON.stringify(valid));
 fiveResult.claims[0].positions=five.map(p=>({...valid.claims[0].positions[0],model:p.member_id}));
 assert.equal(worker.validateLocalAnalysis(fiveResult,five),fiveResult);results.push('five grounded member positions accepted');
 const missingFifth=JSON.parse(JSON.stringify(fiveResult));missingFifth.claims[0].positions.pop();
 assert.throws(()=>worker.validateLocalAnalysis(missingFifth,five));results.push('fifth member cannot be silently omitted');
 worker.fixtureResult=fiveResult;
 vm.runInContext('engine={chat:{completions:{create:async(input)=>{globalThis.sentInput=input;return {choices:[{finish_reason:"stop",message:{content:JSON.stringify(fixtureResult)}}]};}}}};',worker);
 await worker.analyzeCouncil({positions:five,question:'Python?',analysis_instructions:'Classify',analysis_schema:{}});
 assert.equal(JSON.parse(worker.sentInput.messages[1].content).positions.length,5);results.push('worker inference receives all five members');
 await assert.rejects(worker.analyzeCouncil({positions:[...five,{...five[0],member_id:'F'}],analysis_instructions:'Classify',analysis_schema:{}}),/context budget/);results.push('six-member worker task rejected');
 vm.runInContext('engine={chat:{completions:{create:async()=>({choices:[{finish_reason:"length",message:{content:"{}}"}}]})}}};',worker);
 await assert.rejects(worker.complete('instructions','data',20),/output budget/); results.push('truncated worker output rejected');
 const quoted=positions.map(p=>({...p,quotes:[{id:p.member_id+':Q1',text:p.answer}]}));
 const refResult=JSON.parse(JSON.stringify(valid));refResult.claims[0].positions=quoted.map(p=>({model:p.member_id,quote_id:p.quotes[0].id}));
 assert.equal(worker.validateLocalAnalysis(refResult,quoted),refResult);results.push('local reference contract resolves genuine source spans');
 refResult.claims[0].positions[0].quote_id='B:Q1';assert.throws(()=>worker.validateLocalAnalysis(refResult,quoted));results.push('cross-member quote reference rejected');
 worker.fixtureResult={claims:[{claim:'Python offers readable syntax',importance:5,agreement_level:'same',what_differs:'',positions:{A:'A:Q1',B:'B:Q1'}}]};
 vm.runInContext('engine={chat:{completions:{create:async()=>({choices:[{finish_reason:"stop",message:{content:JSON.stringify(fixtureResult)}}]})}}};',worker);
 const compact=await worker.analyzeCouncil({positions:quoted,question:'Python',analysis_instructions:'Classify',analysis_schema:{}});
 assert.equal(compact.claims[0].positions[0].quote_id,'A:Q1');assert.equal(compact.claims[0].positions.length,2);
 results.push('compact member map expands to grounded shared contract');
 const grammar=worker.compactCouncilGrammar({analysis_schema:{properties:{claims:{items:{properties:{positions:{type:'object'}}}}}},previous_claims:[]},quoted);
 assert.match(grammar,/root ::=/);assert.match(grammar,/A:Q1/);assert.ok(!grammar.includes('[ \"\\n\\t]*'));
 assert.ok(grammar.includes('mostly_same')&&grammar.includes('opposite'));
 results.push('local JSON grammar bounds whitespace without forcing agreement');

 const client=new app.Client(); let terminated=false;
 client.ready=true; client.worker={postMessage(message){if(message.type==="cancel") {clearTimeout(client.cancelTimer);client.cancelling=null;}},terminate(){terminated=true;}};
 await assert.rejects(client.request('analyze_council',{},10),/timed out/);
 assert.equal(client.pending.size,0); assert.equal(client.failed,false); assert.equal(terminated,false);
 results.push('worker timeout rejects only the task and retains the loaded model');
 assert.equal(client.snapshot().status,'ready');client.stop();assert.equal(client.snapshot().status,'disabled');results.push('local failure and pause states are truthful');
 worker.fixtureSEO={title:'Python guides for students',description:'Python guides for students explain readable syntax and practical exercises.'};
 vm.runInContext('engine={chat:{completions:{create:async(input)=>{globalThis.sentInput=input;return {choices:[{finish_reason:"stop",message:{content:JSON.stringify(fixtureSEO)}}]};}}}};',worker);
 const seo=await worker.seoDraft('Python guides for students explain readable syntax and practical exercises.');
 assert.equal(seo.title,worker.fixtureSEO.title);assert.equal(worker.sentInput.response_format.type,'json_object');results.push('local SEO uses constrained JSON and grounded page copy');
 worker.fixtureSEO={title:'Python guides for students '+ 'readable syntax and examples '.repeat(4),description:'Python guides for students '+ 'readable syntax and practical exercises '.repeat(6)};
 const fitted=await worker.seoDraft('Python guides for students explain readable syntax and practical exercises.');
 assert.ok(fitted.title.length<=60 && fitted.description.length<=160);results.push('grounded local metadata is fitted to character limits without another inference');
 worker.fixtureSEO={title:'short summary',description:'one atomic claim should be placed here'};
 await assert.rejects(worker.seoDraft('Python guides for students explain readable syntax and practical exercises.'),/Invalid SEO/);results.push('local SEO schema placeholders rejected');
 worker.fixtureSEO={title:'Unrelated spacecraft details',description:'Orbits fluctuate while satellites disappear mysteriously.'};
 await assert.rejects(worker.seoDraft('Python guides for students explain readable syntax and practical exercises.'),/Ungrounded/);results.push('unrelated local SEO output rejected');
 assert.equal(app.evidenceConfidenceLabel({evidence_required:true,evidence_status:'Checked',evidence_confidence:null}),'Not scored');results.push('checked evidence without a numeric score stays Not scored');
 const cold=new app.Client(); cold.worker={postMessage(){throw Error('should not send');}};
 await assert.rejects(cold.analyzeCouncil({max_wait_ms:1000}),/still loading/); results.push('cold model skipped immediately');
 await assert.rejects(cold.analyzeCouncil({max_wait_ms:0}),/preserve/);results.push('request circuit skips browser inference without posting to worker');
 results.push(...await require("./account_recovery.cjs")());
 console.log(JSON.stringify({passed:results.length,checks:results},null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});
