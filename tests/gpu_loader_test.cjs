// Explicit fake WebGPU/library; no model download or remote AI request.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'..','static','local_ai_worker.js'),'utf8');
let passed=0;
function fixture(gpu,library,secure=true){
 const messages=[];const context=vm.createContext({self:{navigator:{gpu},isSecureContext:secure,postMessage:m=>messages.push(m)},console});
 vm.runInContext(source,context);context.fakeLibrary=library;
 vm.runInContext('loadLibrary=async()=>{if(fakeLibrary instanceof Error) throw fakeLibrary; return fakeLibrary;};',context);
 return {context,messages};
}
(async()=>{
 for(const [gpu,secure,code] of [[null,true,'no_webgpu'],[{requestAdapter:async()=>null},true,'no_adapter'],[{},false,'insecure_context']]){
  const {context,messages}=fixture(gpu,{},secure);
  await assert.rejects(context.loadEngine());assert.equal(messages.at(-1).code,code);passed++;
 }
 let requested='';const models=['q4f16_1','q4f32_1'].map(q=>({model_id:`Llama-3.2-1B-Instruct-${q}-MLC`}));
 for(const fp16 of [false,true]){
  const engine={};const lib={prebuiltAppConfig:{model_list:models},CreateMLCEngine:async m=>{requested=m;return engine;}};
  const {context,messages}=fixture({requestAdapter:async()=>({features:new Set(fp16?['shader-f16']:[])})},lib);
  assert.equal(await context.loadEngine(),engine);assert.match(requested,fp16?/q4f16/:/q4f32/);assert.equal(messages.at(-1).type,'ready');passed++;
 }
 const {context,messages}=fixture({requestAdapter:async()=>({features:new Set(['shader-f16'])})},{prebuiltAppConfig:{model_list:models},CreateMLCEngine:async()=>{throw Error('Failed to fetch private-url');}});
 await assert.rejects(context.loadEngine());assert.equal(messages.at(-1).code,'model_download');assert.ok(!JSON.stringify(messages).includes('private-url'));passed++;
 context.fakeLibrary={prebuiltAppConfig:{model_list:models},CreateMLCEngine:async()=>({recovered:true})};
 assert.equal((await context.loadEngine()).recovered,true);passed++;
 const cancellation=fixture({requestAdapter:async()=>null},{});
 let release,interrupts=0;
 cancellation.context.engineFixture={interruptGenerate(){interrupts++;release();},chat:{completions:{create:async()=>{await new Promise(r=>release=r);return {choices:[{finish_reason:'stop',message:{content:JSON.stringify({title:'Python guides for students',description:'Python guides for students explain readable syntax and practical exercises.'})}}]};}}}};
 vm.runInContext('engine=engineFixture',cancellation.context);
 cancellation.context.self.onmessage({data:{type:'seo_draft',id:'cancel1',text:'Python guides for students explain readable syntax and practical exercises.'}});
 await new Promise(r=>setTimeout(r,0));
 cancellation.context.self.onmessage({data:{type:'cancel',id:'cancel1'}});
 await vm.runInContext('queue',cancellation.context);
 assert.equal(interrupts,1);assert.equal(cancellation.messages.at(-1).type,'cancelled');assert.ok(!cancellation.messages.some(m=>m.type==='result'));passed++;
 assert.equal(vm.runInContext('engine===engineFixture',cancellation.context),true);passed++;
 console.log(JSON.stringify({passed,checks:'GPU absence, adapter, origin, FP16/FP32, safe download error and retry'}));
})().catch(error=>{console.error(error);process.exitCode=1;});
