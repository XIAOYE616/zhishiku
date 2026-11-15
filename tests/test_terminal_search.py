import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo
from services.terminal_tools import needs_web
from services.web_search import web_search, WebSearchError


class SearchTests(unittest.IsolatedAsyncioTestCase):
    def test_spoken_intent_and_user_controls(self):
        self.assertTrue(needs_web('查询今天的科技新闻'))
        self.assertTrue(needs_web('最新的人工智能进展'))
        self.assertFalse(needs_web('介绍知识库里的项目'))
        self.assertFalse(needs_web('今天星期几'))
        self.assertFalse(needs_web('不要联网，介绍新闻分类'))
        self.assertFalse(needs_web('今天科技新闻','off'))
        self.assertTrue(needs_web('介绍项目','on'))

    async def call(self, query, items, status=200):
        captured={}
        class Response:
            def __init__(self):self.status=status
            async def __aenter__(self):return self
            async def __aexit__(self,*a):pass
            def raise_for_status(self):pass
            async def json(self):return {'results':items}
        class Client:
            def __init__(self,*a,**k):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*a):pass
            def post(self,url,headers,json):captured.update(json);return Response()
        with patch('services.web_search.aiohttp.ClientSession',Client),patch.dict('os.environ',{'TAVILY_API_KEY':'test-only'}),patch('services.time_tool.get_current_time',return_value=datetime(2026,10,16,12,tzinfo=ZoneInfo('Asia/Shanghai'))):
            results=await web_search(query)
        return results,captured

    async def test_today_rejects_old_unknown_and_future_dates(self):
        items=[{'title':name,'url':'https://example.com/'+name,'content':'test','published_date':date} for name,date in [
            ('today','Fri, 16 Oct 2026 01:00:00 GMT'),('old','Thu, 15 Oct 2026 01:00:00 GMT'),
            ('unknown',None),('future','Fri, 16 Oct 2026 10:00:00 GMT')]]
        results,request=await self.call('今天新闻',items)
        self.assertEqual([r['title'] for r in results],['today'])
        self.assertEqual(request['topic'],'news');self.assertEqual(request['start_date'],'2026-10-16')
        self.assertEqual(request['end_date'],'2026-10-17');self.assertTrue(request['filter_by_published_date'])

    async def test_quota_error_is_actionable(self):
        with self.assertRaisesRegex(WebSearchError,'额度'):
            await self.call('最新新闻',[],429)

    async def test_unsafe_source_url_is_discarded(self):
        results,_=await self.call('搜索文档',[{'url':'javascript:alert(1)','content':'x'}])
        self.assertEqual(results,[])

    async def test_technology_query_filters_off_topic_news(self):
        items=[{'title':'芯片和人工智能新技术','url':'https://example.com/chip','content':'芯片发布','published_date':'Fri, 16 Oct 2026 01:00:00 GMT'},
               {'title':'社会事件','url':'https://example.com/other','content':'政务活动','published_date':'Fri, 16 Oct 2026 01:00:00 GMT'}]
        results,_=await self.call('今天科技新闻',items)
        self.assertEqual([r['title'] for r in results],['芯片和人工智能新技术'])

    async def test_specific_technology_entity_is_not_replaced_by_generic_news(self):
        _,request=await self.call('DeepSeek最新人工智能新闻',[{'title':'DeepSeek人工智能发布','url':'https://example.com/deepseek','content':'人工智能模型发布'}])
        self.assertIn('DeepSeek',request['query'])


if __name__=='__main__':unittest.main()
