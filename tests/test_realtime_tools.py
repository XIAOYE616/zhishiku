"""Retained weather/cache adapters and normal chat pipeline, without topic routing."""
import asyncio
import base64
import json
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock,Mock,patch
from zoneinfo import ZoneInfo
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
import main
from models.user import Base,User
from models.chat import Conversation,Message
from schemas.chat import Chat
from services import weather_tool as weather,tool_cache
from services import chat_service
from routers import chat as routes

NOW=datetime(2026,11,16,14,30,tzinfo=ZoneInfo('Asia/Shanghai'))

def history_weather(city='长春'):
    return [Obj(role='assistant',sources_json=[{'source_type':'web','tool':'weather','location_query':city}])]


class ToolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.values={}
        async def get(key):return self.values.get(key)
        async def set_(key,value,ex):self.values[key]=value
        self.cache=Obj(get=AsyncMock(side_effect=get),set=AsyncMock(side_effect=set_))
        self.stack=[]
        for context in [patch.object(tool_cache,'get_cache_client',return_value=self.cache),patch.object(weather,'get_current_time',return_value=NOW)]:
            context.start();self.stack.append(context)
    async def asyncTearDown(self):
        for context in reversed(self.stack):context.stop()

    async def test_cache_coalesces_requests_and_survives_outage(self):
        async def load():await asyncio.sleep(.02);return {'text':'value'}
        loader=AsyncMock(side_effect=load)
        values=await asyncio.gather(*(tool_cache.cached_tool('test',{'q':'same'},loader) for _ in range(6)))
        loader.assert_awaited_once();self.assertEqual([v[0] for v in values],[{'text':'value'}]*6)
        _,hit=await tool_cache.cached_tool('test',{'q':'same'},loader);self.assertTrue(hit)
        self.cache.get.side_effect=RuntimeError('offline');self.cache.set.side_effect=RuntimeError('offline')
        value,_=await tool_cache.cached_tool('test',{'q':'new'},loader);self.assertEqual(value['text'],'value')

    async def test_cancelled_waiter_does_not_cancel_shared_request(self):
        started,release=asyncio.Event(),asyncio.Event()
        async def load():started.set();await release.wait();return {'result':'retained'}
        loader=AsyncMock(side_effect=load)
        first=asyncio.create_task(tool_cache.cached_tool('cancel',{},loader));await started.wait()
        second=asyncio.create_task(tool_cache.cached_tool('cancel',{},loader));first.cancel()
        with self.assertRaises(asyncio.CancelledError):await first
        release.set()
        self.assertEqual((await second)[0]['result'],'retained');loader.assert_awaited_once()

    async def test_weather_current_city_lookup_and_cache(self):
        responses=[{'code':'200','location':[{'id':'101060101','name':'长春','lat':'43.88','lon':'125.32'}]},
                   {'validTime':NOW.isoformat(),'condition':{'text':'晴'},'temperature':{'value':-2,'unit':'°C'},'metadata':{'attributions':['https://developer.qweather.com/attribution.html']}}]
        with patch.object(weather,'configuration',return_value=('https://test.qweatherapi.com',{})),patch.object(weather,'request',AsyncMock(side_effect=responses)) as request:
            first=await weather.get_weather('长春现在天气怎么样');second=await weather.get_weather('长春现在天气怎么样')
        self.assertIn('-2°C',first['answer']);self.assertIn('缓存',second['answer']);self.assertTrue(second['cached'])
        self.assertEqual(request.await_count,2);self.assertEqual(first['sources'][0]['tool'],'weather')

    async def test_weather_forecast_uses_selected_date_not_top_result(self):
        part=lambda label:{'condition':{'text':label},'temperatureMin':{'value':-5,'unit':'°C'},'temperatureMax':{'value':2,'unit':'°C'}}
        response={'days':[{'daytime':{'forecastStartTime':'2026-11-16T07:00:00+08:00',**part('晴')},'nighttime':part('晴')},
                          {'daytime':{'forecastStartTime':'2026-11-17T07:00:00+08:00',**part('小雪')},'nighttime':part('阴')}]}
        with patch.object(weather,'configuration',return_value=('https://test.qweatherapi.com',{})),patch.object(weather,'request',AsyncMock(side_effect=[{'code':'200','location':[{'id':'1','name':'长春','lat':'43.88','lon':'125.32'}]},response])):
            result=await weather.get_weather('长春明天天气怎么样')
        self.assertIn('2026-11-17',result['answer']);self.assertIn('小雪',result['answer'])

    async def test_missing_city_credentials_ambiguous_city_and_bad_date(self):
        result=await weather.get_weather('今天天气怎么样');self.assertIn('哪个城市',result['answer'])
        with patch.dict('os.environ',{'QWEATHER_HOST':'','QWEATHER_API_KEY':''}):
            with self.assertRaisesRegex(weather.WeatherError,'尚未配置'):await weather.get_weather('长春天气')
        with self.assertRaisesRegex(weather.WeatherError,'日期无效'):await weather.get_weather('长春2026-13-44天气')
        candidates={'code':'200','location':[{'name':'朝阳','adm1':'北京'},{'name':'朝阳','adm1':'辽宁'}]}
        with patch.object(weather,'configuration',return_value=('https://test.qweatherapi.com',{})),patch.object(weather,'request',AsyncMock(return_value=candidates)):
            result=await weather.get_weather('朝阳天气');self.assertIn('多个匹配',result['answer'])

    async def test_invalid_provider_data_not_cached_as_success(self):
        with patch.object(weather,'configuration',return_value=('https://test.qweatherapi.com',{})),patch.object(weather,'request',AsyncMock(side_effect=[{'code':'200','location':[{'id':'1','name':'长春','lat':'43','lon':'125'}]},{'validTime':NOW.isoformat()}])):
            with self.assertRaises(weather.WeatherError):await weather.get_weather('长春天气')
        self.assertEqual(len(self.values),1) # successful geo only; bad current weather is not cached
        with self.assertRaisesRegex(weather.WeatherError,'过旧'):
            weather.weather_lines({'validTime':'2020-01-01T00:00Z','condition':{'text':'晴'},'temperature':{'value':1,'unit':'°C'}},False,'2026-11-16')

    async def test_jwt_signing_and_untrusted_host(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives import serialization
        private=Ed25519PrivateKey.generate()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'key.pem';path.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
            env={'QWEATHER_HOST':'test.qweatherapi.com','QWEATHER_DEVELOPER_ID':'Q12345ABCD','QWEATHER_PROJECT_ID':'project','QWEATHER_KEY_ID':'kid','QWEATHER_PRIVATE_KEY_PATH':str(path)}
            with patch.dict('os.environ',env):
                _,headers=weather.configuration();token=headers['Authorization'][7:];header,payload,signature=token.split('.')
                private.public_key().verify(base64.urlsafe_b64decode(signature+'=='),(header+'.'+payload).encode())
                self.assertEqual(json.loads(base64.urlsafe_b64decode(payload+'=='))['sub'],'project')
                self.assertEqual(json.loads(base64.urlsafe_b64decode(payload+'=='))['iss'],'Q12345ABCD')
            with patch.dict('os.environ',{**env,'QWEATHER_DEVELOPER_ID':''}):
                with self.assertRaisesRegex(weather.WeatherError,'缺少开发者ID'):weather.configuration()
            with patch.dict('os.environ',{'QWEATHER_HOST':'127.0.0.1:8002'}):
                with self.assertRaises(weather.WeatherError):weather.configuration()





class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine=create_async_engine('sqlite+aiosqlite:///:memory:')
        async with self.engine.begin() as c:await c.run_sync(Base.metadata.create_all)
        self.sessions=async_sessionmaker(self.engine,expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([User(userid=1,password='test'),User(userid=2,password='test')]);await db.flush()
            conversation=Conversation(user_id=1,title='test');db.add(conversation);await db.commit();self.cid=conversation.id
    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_old_environment_switch_cannot_restore_removed_routing(self):
        questions=[('现在几点',False),('长春明天天气怎么样',False),('看看今天的科技新闻',True),('CPU温度80度正常吗',False)]
        async with self.sessions() as db:
            for question,use_web in questions:
                with self.subTest(question=question),patch.dict('os.environ',{'INTENT_ROUTING_ENABLED':'true'}),patch.object(chat_service,'require_local_llm',AsyncMock()),patch.object(chat_service,'build_conversation_context',AsyncMock(return_value=[{'role':'user','content':question}])),patch.object(chat_service,'decide_knowledge',AsyncMock(return_value=(False,question))),patch.object(chat_service,'build_memory_context',AsyncMock(return_value='')),patch.object(chat_service,'search_with_context',AsyncMock(return_value=([{'title':'测试来源','url':'https://example.com','content':'检索资料'}],{'searched':True,'attempts':1,'query':question,'enough':True}))) as search,patch.object(routes,'ask_llm',AsyncMock(return_value='正常问答生成的回答')) as generate:
                    answer=await routes.chat.__wrapped__(Chat(conversation_id=self.cid,message=question,use_web=use_web,knowledge_mode='off'),User(userid=1,password='test'),db)
                    generate.assert_awaited_once();self.assertEqual(answer['intent'],'normal')
                    self.assertEqual(answer['answer'],'正常问答生成的回答')
                    self.assertEqual(search.await_count,int(use_web))

    async def test_stream_and_regenerate_use_normal_model(self):
        async def tokens(*args,**kwargs):yield '正常流式回答'
        async with self.sessions() as db:
            with patch.dict('os.environ',{'INTENT_ROUTING_ENABLED':'true'}),patch.object(chat_service,'require_local_llm',AsyncMock()),patch.object(chat_service,'build_conversation_context',AsyncMock(return_value=[{'role':'user','content':'现在几点'}])),patch.object(chat_service,'build_memory_context',AsyncMock(return_value='')),patch.object(chat_service,'decide_knowledge',AsyncMock(return_value=(False,'现在几点'))),patch.object(routes,'stream_llm',side_effect=tokens) as model:
                response=await routes.chat_stream.__wrapped__(Chat(conversation_id=self.cid,message='现在几点',knowledge_mode='off'),User(userid=1,password='test'),db)
                self.assertEqual(''.join([v async for v in response.body_iterator]),'正常流式回答')
                self.assertEqual(response.headers['x-intent-routing'],'disabled')
                self.assertEqual(response.headers['x-response-route'],'normal');self.assertEqual(response.headers['x-fast-reply'],'0')
                repeated=await routes.chat_stream.__wrapped__(Chat(conversation_id=self.cid,message='',regenerate=True,knowledge_mode='off'),User(userid=1,password='test'),db)
                self.assertEqual(''.join([v async for v in repeated.body_iterator]),'正常流式回答')
                self.assertEqual(model.call_count,2)




    async def test_fast_path_keeps_ownership_check(self):
        from fastapi import HTTPException
        async with self.sessions() as db:
            with self.assertRaises(HTTPException) as error:
                await routes.chat.__wrapped__(Chat(conversation_id=self.cid,message='现在几点'),User(userid=2,password='test'),db)
            self.assertEqual(error.exception.status_code,404)

    async def test_normal_chat_model_failure_does_not_save_new_user_message(self):
        from fastapi import HTTPException
        async with self.sessions() as db:
            with patch.object(chat_service,'require_local_llm',AsyncMock(side_effect=HTTPException(503,'model unavailable'))):
                with self.assertRaises(HTTPException):
                    await chat_service.prepare_chat(Chat(conversation_id=self.cid,message='你好'),User(userid=1,password='test'),db)
            self.assertEqual((await db.scalars(select(Message))).all(),[])


if __name__=='__main__':unittest.main()
