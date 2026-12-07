import copy
import json
import time
import unittest
from unittest.mock import patch
from evidence_engine import public_source_url, verify_with_web, _parse_report
from gatekeeper import classify_query

class EvidenceTests(unittest.TestCase):
    def report(self):
        url='https://8.8.8.8/document'
        report={'summary':'Source support checked.','claims':[{'claim':'The record states the policy date.','importance':4,'status':'supported','note':'The published record supports it.','sources':[{'url':url}]}]}
        return {'usage':{'server_tool_use':{'web_search_requests':1}},'choices':[{'finish_reason':'stop','message':{'content':json.dumps(report),'annotations':[{'type':'url_citation','url_citation':{'url':url,'title':'<b>Public record</b>','content':'The record states the policy date.'}}]}}]}
    def test_disabled_is_unavailable_without_call(self):
        with patch.dict('os.environ',{'ELENQ_ENABLE_WEB_SEARCH':'false'}),patch('evidence_engine.call_openrouter_search') as remote:
            result=verify_with_web('latest fact',[],time.time()+10)
            self.assertEqual(result['status'],'Unavailable'); remote.assert_not_called()
    def test_checked_requires_observed_search_and_citations(self):
        data=self.report(); self.assertEqual(_parse_report(data,time.time()+5)['status'],'Checked')
        data['usage']={}; self.assertEqual(_parse_report(data,time.time()+5)['status'],'Unavailable')
        data=self.report(); data['choices'][0]['message']['annotations']=[]
        self.assertEqual(_parse_report(data,time.time()+5)['status'],'Unavailable')
    def test_truncated_evidence_never_checked(self):
        data=self.report(); data['choices'][0]['finish_reason']='length'
        self.assertEqual(_parse_report(data,time.time()+5)['status'],'Unavailable')
    def test_unsafe_urls_rejected(self):
        for url in ['file:///etc/passwd','http://localhost','http://127.0.0.1','http://10.0.0.1','http://169.254.169.254','http://[::1]','http://2130706433','http://0x7f000001','http://example.local','https://user:pass@8.8.8.8','https://8.8.8.8:22/a','javascript:alert(1)']:
            self.assertIsNone(public_source_url(url),url)
    def test_dns_private_targets_rejected(self):
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('10.1.2.3',443))]):
            self.assertIsNone(public_source_url('https://public-looking.example'))
    def test_current_fact_routes_evidence_even_manual(self):
        self.assertEqual(classify_query('What is the latest RBI repo rate?',[],'Direct')['route'],'Deep Verify')
        self.assertEqual(classify_query('Compare current party policies',[],'Council')['route'],'Deep Verify')
    def test_evidence_score_ignores_model_number(self):
        data=self.report(); content=json.loads(data['choices'][0]['message']['content']); content['claims'][0]['support_score']=100
        data['choices'][0]['message']['content']=json.dumps(content)
        result=_parse_report(data,time.time()+5)
        self.assertEqual(result['confidence'],85)
        self.assertEqual(result['claims'][0]['sources'][0]['title'],'Public record')

    def test_enabled_search_adapter_returns_checked_report(self):
        with patch.dict('os.environ',{'ELENQ_ENABLE_WEB_SEARCH':'true'}), patch('evidence_engine.call_openrouter_search',return_value={'success':True,'data':self.report()}) as search:
            result=verify_with_web('Check policy date',[],time.time()+10)
        self.assertEqual(result['status'],'Checked');search.assert_called_once()
