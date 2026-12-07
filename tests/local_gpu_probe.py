"""Manual, provider-free browser inference check; registered only by test server."""
from flask import Response, jsonify, request
from pathlib import Path
from agreement_engine import validate_analysis
from council import _local_task
import time


def register(app):
    text = 'Solar batteries reduce evening grid demand and improve household backup reliability. Battery capacity limits backup duration.'
    members=[{'member_id':seat,'model':model,'answer':text,'active_claim_positions':{}}
             for seat,model in zip('ABC',('groq::openai/gpt-oss-120b','gemini::gemini-3.6-flash','mistral::mistral-small-latest'))]
    def fixture():
        import copy
        selected = copy.deepcopy(members)
        if request.args.get('case') == 'opposite':
            selected[2]['answer'] = 'Solar batteries do not reduce evening grid demand and do not improve household backup reliability. Battery capacity limits backup duration.'
        return selected

    @app.get('/test-only/local-gpu')
    def page():
        return Response('''<!doctype html><html lang="en"><title>ELENQ local classification check</title>
<body style="background:#081326;color:#edf4ff;font:18px system-ui;padding:32px">
<h1>ELENQ local classification check</h1><p>Synthetic Council fixture. No AI provider calls or private conversation data.</p>
<label>Fixture <select id="fixture"><option value="same">Identical conclusions</option><option value="opposite">Opposing conclusion</option></select></label><br><button id="run">Run browser-only classification</button><pre id="result" role="status" style="white-space:pre-wrap"></pre>
<script src="/test-only/local-gpu.js"></script></body></html>''',mimetype='text/html')
    @app.get('/test-only/probe-worker.js')
    def debug_worker():
        # This route is never registered in app.py. Only synthetic fixture output
        # is rendered in the isolated test page, never logged or stored.
        source=(Path(__file__).resolve().parents[1]/'static/local_ai_worker.js').read_text(encoding='utf-8')
        source=source.replace('throw new Error("Local analysis exceeded its output budget.");',
            'send("probe_output", {output: choice.message.content}); throw new Error("Local analysis exceeded its output budget.");')
        source=source.replace('return output.trim();', 'send("probe_output", {output}); return output.trim();')
        source=source.replace('message: safeTaskError(error)', 'message: String(error.message || error)')
        return Response(source,mimetype='text/javascript')
    @app.get('/test-only/local-gpu.js')
    def runner():
        return Response('''const button=document.getElementById('run'), output=document.getElementById('result');
button.onclick=async()=>{
 button.disabled=true;output.textContent='Loading browser model…';
 const session=await(await fetch('/api/session')).json();
 const selected=document.getElementById('fixture').value;
 const worker=new Worker('/test-only/probe-worker.js',{type:'module'});
 let timer,started,diagnostic="";
 const done=text=>{clearTimeout(timer);output.textContent=text;worker.terminate();button.disabled=false;};
 worker.onerror=()=>done('FAIL: worker unavailable');
 worker.onmessage=async({data})=>{
  if(data.type==='probe_output')diagnostic=String(data.output).slice(0,1400);
  if(data.type==='progress') output.textContent='Loading '+Math.round(data.progress*100)+'%';
  if(data.type==='engine_error'||data.type==='task_error')done('FAIL: '+data.message+'\\n'+diagnostic);
  if(data.type==='ready'){
   const task=await(await fetch('/test-only/local-task?case='+selected)).json();started=performance.now();
   output.textContent='Classifying three complete public positions locally…';
   timer=setTimeout(()=>done('FAIL: classification exceeded 30 seconds'),30000);
   worker.postMessage({type:'analyze_council',id:'probe',task});
  }
  if(data.type==='result'){
   clearTimeout(timer);
   const check=await(await fetch('/test-only/local-validate?case='+selected,{method:'POST',headers:{'Content-Type':'application/json','X-ELENQ-CSRF':session.csrf_token},body:JSON.stringify(data.result)})).json();
   done(JSON.stringify({...check,classification:data.result.claims,seconds:Number(((performance.now()-started)/1000).toFixed(2))},null,2));
  }
 };
 worker.postMessage({type:'load'});
};''',mimetype='text/javascript')
    @app.get('/test-only/local-task')
    def task():
        return jsonify(_local_task({'question':'Compare the value and limits of solar batteries.','history':[],
            'members':fixture(),'round_number':0,'synthesis_reserve':14,'absolute_deadline':time.time()+60}))
    @app.post('/test-only/local-validate')
    def validate():
        result=validate_analysis(request.get_json(),fixture())
        expected = (result is None or result['agreement'] <= 65) if request.args.get('case') == 'opposite' else (result and result['agreement'] == 100)
        return jsonify(passed=bool(expected),grounding_passed=bool(result),validated_claims=len(result['claims']) if result else 0,
                       agreement=result['agreement'] if result else None,
                       outcome='Validated classification' if result else 'Unsafe classification rejected; remote fallback required',
                       provider_calls=0,scope='Synthetic fixture only')
