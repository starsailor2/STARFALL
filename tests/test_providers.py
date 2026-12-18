"""Provider chain: fallback rules, key storage, Claude request tuning, chat + computer fallback.
No network: the failing providers fail locally, and the answering one is the offline fake."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'desktop')]
import windows_codex;windows_codex.install()
import providers as models
from freefall.providers.base import ProviderError
from freefall.providers.fake import FakeProvider


class Failing:
    def __init__(self,name,error,after=0):self.name,self.error,self.after=name,error,after;self.coordinate_space='pixels'
    async def stream(self,messages,**kw):
        for _ in range(self.after):yield 'partial '
        raise ProviderError(self.error)


async def collect(provider):
    return ''.join([chunk async for chunk in provider.stream([])])


class FallbackRules(unittest.TestCase):
    def test_availability_errors_fall_back(self):
        for text in ('Codex error: You’ve hit your usage limit.','HTTP 429 Too Many Requests','503 overloaded',
                     'no Anthropic API key (set ANTHROPIC_API_KEY)','invalid_api_key','connection refused',
                     'the Codex CLI is not signed in','the Codex turn took longer than 180 s'):
            self.assertTrue(models.should_fall_back(text),text)
    def test_content_errors_do_not(self):
        for text in ('Chat mode refused a computer-action command.','The model returned no chat response',
                     'Blocked by the safety gate'):
            self.assertFalse(models.should_fall_back(text),text)


class Wrapper(unittest.TestCase):
    def test_switches_before_output_and_stays_switched(self):
        switched=[];notes=[]
        chain=models.FallbackProvider([Failing('chatgpt:default','usage limit'),FakeProvider('b',script='answer "hi"\n')],
                                      on_switch=switched.append,notify=lambda f,n:notes.append(n))
        self.assertIn('answer "hi"',asyncio.run(collect(chain)))
        self.assertEqual(chain.name,'fake:b');self.assertEqual(len(switched),1);self.assertEqual(notes,['fake:b'])
        asyncio.run(collect(chain));self.assertEqual(len(switched),1)  # sticky
    def test_no_replay_after_partial_output(self):
        chain=models.FallbackProvider([Failing('a','503 overloaded',after=1),FakeProvider('b')])
        with self.assertRaises(ProviderError):asyncio.run(collect(chain))
        self.assertEqual(chain.index,0)
    def test_content_error_is_not_retried_elsewhere(self):
        chain=models.FallbackProvider([Failing('a','The model returned no chat response'),FakeProvider('b')])
        with self.assertRaises(ProviderError):asyncio.run(collect(chain))
    def test_attributes_come_from_the_active_provider(self):
        chain=models.FallbackProvider([Failing('first','x'),FakeProvider('b')])
        self.assertEqual(chain.coordinate_space,'pixels');self.assertEqual(chain.name,'first')


class Chain(unittest.TestCase):
    def test_api_models_need_a_key_primary_always_kept(self):
        settings={'provider':'anthropic:claude-opus-5-5','fallbacks':['openai:gpt-6-luna','chatgpt:default','ollama:x','chatgpt:default']}
        self.assertEqual(models.chain(settings,{}),['anthropic:claude-opus-5-5','chatgpt:default','ollama:x'])
        self.assertEqual(models.chain(settings,{'OPENAI_API_KEY':'k'}),
                         ['anthropic:claude-opus-5-5','openai:gpt-6-luna','chatgpt:default','ollama:x'])
    def test_credential_manager_round_trip(self):
        name='STARFALL_SELFTEST_KEY'
        try:
            models.save_key(name,'sk-test-1234567890abcd')
            self.assertEqual(models.load_key(name),'sk-test-1234567890abcd')
            self.assertEqual(models.key_hint(name),'…abcd')
            with self.assertRaises(ValueError):models.save_key(name,'has spaces in it')
        finally:models.delete_key(name)
        self.assertEqual(models.load_key(name),'')


class ClaudeTuning(unittest.TestCase):
    def test_claude_5_requests_get_room_to_think_and_low_effort(self):
        models.install()
        from freefall.providers import anthropic
        from freefall.types import Message
        payload=anthropic.build_payload('claude-opus-5-5',[Message('user','hi')],[],1000)
        self.assertGreaterEqual(payload['max_tokens'],8000)
        self.assertEqual(payload['output_config'],{'effort':'low'})
        self.assertNotIn('thinking',payload);self.assertNotIn('temperature',payload)
        old=anthropic.build_payload('claude-3-haiku',[Message('user','hi')],[],1000)
        self.assertEqual(old['max_tokens'],1000);self.assertNotIn('output_config',old)


class ChatFallback(unittest.TestCase):
    def test_chat_answers_from_the_next_provider(self):
        from conversation import chat_turn
        rows=[]
        asyncio.run(chat_turn({'text':'hi','messages':[{'role':'user','content':'hi'}]},
            [Failing('chatgpt:default','You’ve hit your usage limit. try again at 5:16 PM.'),FakeProvider('b',script='answer "Fallback works."\n')],
            lambda kind,**d:rows.append({'type':kind,**d})))
        result=[r for r in rows if r['type']=='result'][-1]
        self.assertEqual((result['status'],result['summary'],result['provider']),('done','Fallback works.','fake:b'))
        self.assertTrue(result['fallback_from'])
        self.assertTrue(any('unavailable' in r.get('text','') for r in rows if r['type']=='status'))


class ComputerFallback(unittest.TestCase):
    def test_dry_run_task_falls_back_from_claude_without_key(self):
        env={k:v for k,v in os.environ.items() if k not in ('ANTHROPIC_API_KEY','CLAUDE_API_KEY')}
        with tempfile.TemporaryDirectory() as folder:
            script=Path(folder)/'plan.txt';script.write_text('done "Fallback planner answered"\n',encoding='utf-8')
            env['FREEFALL_FAKE_SCRIPT_FILE']=str(script)
            req={'type':'run','req':'t1','text':'explain what is on screen in one word','mode':'dry-run',
                 'provider':'anthropic:claude-opus-5-5','providers':['anthropic:claude-opus-5-5','fake:scripted']}
            # The same long-lived desktop worker the app uses.
            proc=subprocess.Popen([sys.executable,'-I','-B',str(ROOT/'desktop/worker.py'),'--desktop-server'],stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',env=env,
                creationflags=subprocess.CREATE_NO_WINDOW)
            for message in ({'type':'start','screen':True,'provider':'fake:scripted'},req):
                proc.stdin.write(json.dumps(message)+'\n');proc.stdin.flush()
            rows=[]
            for line in proc.stdout:
                if line.startswith('{'):rows.append(json.loads(line))
                if rows and rows[-1]['type']=='result':break
            proc.stdin.write(json.dumps({'type':'shutdown'})+'\n');proc.stdin.flush()
            proc.stdin.close();proc.wait(30)
        result=[r for r in rows if r['type']=='result'][-1]
        self.assertEqual(result['status'],'done',rows[-6:])
        self.assertTrue(any(r['type']=='provider' and r['name']=='fake:scripted' for r in rows))
        self.assertFalse(any(r['type']=='command' and r.get('verb') not in ('done','say') for r in rows))


if __name__=='__main__':unittest.main(verbosity=2)
