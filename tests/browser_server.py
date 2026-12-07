import os,sys,tempfile
from pathlib import Path
import dotenv
import requests

dotenv.load_dotenv=lambda *a,**kw:False
for name in ('OPENROUTER_API_KEY','GROQ_API_KEY','GEMINI_API_KEY','MISTRAL_API_KEY'):
    os.environ[name]='offline-browser-test-key'
os.environ['ELENQ_ENABLE_WEB_SEARCH']='false'
os.environ["ELENQ_SERVICE_SETTINGS_PATH"] = ""
os.environ['ELENQ_ENV']='development'
os.environ['ELENQ_CREDENTIAL_KEY']=''
os.environ['ELENQ_LOCAL_MODEL']=''
folder=tempfile.TemporaryDirectory(prefix='elenq-browser-')
os.environ['ELENQ_DATABASE_PATH']=str(Path(folder.name)/'test.sqlite3')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
requests.sessions.Session.request=lambda *a,**kw: (_ for _ in ()).throw(AssertionError('External HTTP disabled in browser test server'))
import app as application
import public_web
public_web._fetch=lambda *a,**kw: (_ for _ in ()).throw(AssertionError("External page retrieval disabled in browser test server"))
# Cookies are host-scoped, not port-scoped; isolate the test runtime from a live local app.
application.COOKIE="elenq_offline_test_session"
attempts={}
def fake_model(question,*args,**kwargs):
    from flask import g
    attempt_key=(g.user['id'],question)
    attempts[attempt_key]=attempts.get(attempt_key,0)+1
    if question == 'Offline failure recovery':
        if attempts[attempt_key] == 1:
            raise RuntimeError('private-exception-must-not-leak')
        answer='Recovered the original offline request.'
    elif question == 'try again':
        raise AssertionError('Retry must resolve the original question before model invocation')
    else:
        answer='A complete offline browser test answer.'
    return {'success':True,'answer':answer,'actual_model':'mock::direct'}
application.ask_model=fake_model
import media_engine
from test_media import png
media_engine.analyze_image=lambda *args,**kwargs: {'success':True,'complete':True,'answer':'The uploaded image was analyzed offline.','model':'mock-image','provider':'gemini'}
media_engine.generate_image=lambda *args,**kwargs: {'success':True,'complete':True,'answer':'Offline generated image.','images':[png()],'model':'mock-image','provider':'gemini'}
# Exercise real HTTP orchestration and database stages with fake inference only.
import council
import review_engine
from test_council import HANDLES, response, analysis
from agreement_engine import validate_analysis
council.select_models=lambda *args,**kwargs: [*HANDLES, "vendor/deepseek:free", "groq::qwen/qwen3.8-27b"]
council.call_model_chain=response
council._remote_analyze=lambda question,history,members,deadline,previous=None: {
    'success':True,'analysis':validate_analysis(analysis('same',members),members,previous)}
council._synthesize=lambda *args,**kwargs: {
    'success':True,'answer':'Complete offline Council synthesis.','actual_model':HANDLES[0],'finish_reason':'stop'}
def fake_review(role,*args,**kwargs):
    return {'success':True,'answer':'Complete offline reviewed answer.' if role=='synthesis' else 'A complete draft.',
            'actual_model':HANDLES[1] if role=='synthesis' else HANDLES[0],'finish_reason':'stop'}
review_engine.call_dynamic_role=fake_review
# Test-only UI runner: accessible through normal browser controls, no Node or
# developer-console injection needed. This route never exists in app.py.
@application.app.get('/test-only/smoke-runner.js')
def smoke_runner():
    from flask import Response
    return Response(Path(__file__).with_name('browser_smoke_runner.js').read_text(encoding='utf-8'),
                    mimetype='text/javascript')

@application.app.after_request
def add_test_controls(response):
    from flask import request
    if request.path == '/' and response.status_code == 200:
        response.set_data(response.get_data(as_text=True).replace('</body>',
            '<script type="module" src="/test-only/smoke-runner.js"></script></body>'))
    return response

from local_gpu_probe import register
register(application.app)

from waitress import create_server
server=create_server(application.app,host='127.0.0.1',port=5097,threads=4,ident='ELENQ-OFFLINE-TEST',max_request_body_size=6*1024*1024)
print('OFFLINE_BROWSER_SERVER_READY',flush=True)
try: server.run()
finally: server.close();folder.cleanup()
