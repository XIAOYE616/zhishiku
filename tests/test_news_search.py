"""News keyword preparation and bounded fallback; provider replies are synthetic."""
import unittest
from datetime import datetime
from importlib import import_module
from unittest.mock import patch
from zoneinfo import ZoneInfo

search = import_module('services.web_search')
NOW = datetime(2026,11,16,14,30,tzinfo=ZoneInfo('Asia/Shanghai'))


def story(title='科技：芯片研究新进展', date='2026-11-16T10:00:00+08:00', key='one'):
    return {'title':title,'url':f'https://example.com/{key}','content':'芯片与人工智能相关科技报道。','published_date':date}


class Response:
    def __init__(self, data, status=200): self.data=data; self.status=status
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    async def json(self): return self.data
    def raise_for_status(self): pass


class Session:
    def __init__(self, replies): self.replies=list(replies); self.requests=[]
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    def post(self,url,**kwargs):
        self.requests.append(kwargs['json'])
        if not self.replies: raise AssertionError('Unexpected additional provider request')
        response=self.replies.pop(0)
        return response if isinstance(response,Response) else Response({'results':response})


class NewsSearchTests(unittest.IsolatedAsyncioTestCase):
    async def invoke(self, query, replies):
        session=Session(replies)
        with patch.dict('os.environ',{'TAVILY_API_KEY':'synthetic-test-key'}), \
             patch.object(search.aiohttp,'ClientSession',return_value=session), \
             patch('services.time_tool.get_current_time',return_value=NOW):
            rows=await search.web_search(query,_quick=True)
        return rows,session.requests

    async def test_conversational_chinese_is_prepared_in_fast_mode(self):
        rows,requests=await self.invoke('看看今天的科技新闻',[[story()]])
        self.assertEqual(len(rows),1); self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['topic'],'news')
        self.assertEqual(requests[0]['search_depth'],'fast')
        self.assertNotIn('看看',requests[0]['query'])
        self.assertNotIn('2026',requests[0]['query'])
        self.assertEqual(requests[0]['max_results'],20)
        self.assertIn('科技',requests[0]['query'])
        self.assertEqual(requests[0]['language'],'zh-cn')
        self.assertNotIn('country',requests[0])
        self.assertTrue(requests[0]['filter_by_published_date'])

    async def test_off_topic_results_never_trigger_a_second_language_request(self):
        irrelevant={**story(),'title':'足球联赛比分预测','content':'英超赛事安排'}
        rows,requests=await self.invoke('今天有什么科技新闻',[[irrelevant],[story()]])
        self.assertEqual(rows,[]);self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['language'],'zh-cn')

    async def test_never_fills_today_with_old_future_or_undated_stories(self):
        rejected=[story(date='2026-11-15T10:00:00+08:00',key='old'),
                  story(date='2026-11-16T16:00:00+08:00',key='future'),
                  story(date=None,key='undated')]
        rows,requests=await self.invoke('今天科技新闻',[rejected,rejected])
        self.assertEqual(rows,[]); self.assertEqual(len(requests),1)

    async def test_yesterday_does_not_search_today_during_fallback(self):
        rows,requests=await self.invoke('看看昨天的科技新闻',[[story(date='2026-11-15T10:00:00+08:00')]])
        self.assertEqual(len(rows),1)
        for request in requests:
            self.assertEqual(request['start_date'],'2026-11-15')
            self.assertEqual(request['end_date'],'2026-11-16')
        self.assertNotIn('2026',requests[0]['query'])

    async def test_keeps_narrow_topic_in_keyword_query(self):
        rows,requests=await self.invoke('请给我3条今天的半导体新闻',[[story()]])
        self.assertIn('半导体',requests[0]['query']); self.assertNotIn('航天',requests[0]['query'])
        self.assertNotIn('3条',requests[0]['query'])
        self.assertEqual(len(rows),1)

    async def test_does_not_supplement_a_valid_small_result_set(self):
        rows,requests=await self.invoke('今天科技新闻',[[story()]])
        self.assertEqual(len(rows),1); self.assertEqual(len(requests),1)

    async def test_non_technology_news_stays_on_single_search(self):
        rows,requests=await self.invoke('今天体育新闻',[[]])
        self.assertEqual(rows,[]); self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['topic'],'news')

    async def test_auth_failure_is_not_retried(self):
        session=Session([Response({},403)])
        with patch.dict('os.environ',{'TAVILY_API_KEY':'synthetic-test-key'}), \
             patch.object(search.aiohttp,'ClientSession',return_value=session):
            with self.assertRaisesRegex(search.WebSearchError,'授权失败'):
                await search.web_search('今天科技新闻',_quick=True)
        self.assertEqual(len(session.requests),1)

    async def test_invalid_parameters_are_not_reported_as_network_outage(self):
        session=Session([Response({},400)])
        with patch.dict('os.environ',{'TAVILY_API_KEY':'synthetic-test-key'}), \
             patch.object(search.aiohttp,'ClientSession',return_value=session):
            with self.assertRaisesRegex(search.WebSearchError,'参数'):
                await search.web_search('今天科技新闻',_quick=True)
        self.assertEqual(len(session.requests),1)

    async def test_finance_page_ai_advertisements_do_not_count_as_tech_evidence(self):
        finance=story('Apartment Investment Q3 Earnings Date',key='finance')
        finance['content']='Advertisement: AI and chip stocks you can buy today.'
        valid=story('AI-written software patches and cybersecurity',key='tech')
        rows,requests=await self.invoke('看看今天的科技新闻',[[finance,valid]])
        self.assertEqual([r['url'] for r in rows],['https://example.com/tech'])
        self.assertEqual(len(requests),1)

    async def test_relevant_news_beyond_old_eight_result_window_is_retained(self):
        ads=[{**story(key=f'ad-{i}'),'title':f'Investor Notice {i}','content':'证券诉讼公告'} for i in range(18)]
        good=[story('AI security update',key='late-tech'),story('Semiconductor development',key='late-chip')]
        rows,requests=await self.invoke('看看今天的科技新闻',[ads+good])
        self.assertEqual([row['url'] for row in rows],[r['url'] for r in good])
        self.assertEqual(len(requests),1);self.assertEqual(requests[0]['max_results'],20)

    async def test_insurance_and_election_sidebars_do_not_establish_tech_relevance(self):
        insurance={**story('How to make health insurance more affordable',key='insurance'),'content':'Related stories: AI revolution, chip industry.'}
        election={**story('Jones defeats Thompson for House seat',key='election'),'content':'Recommended: AI marketing tools.'}
        hardware=story('Smart Dock With Remote IT Management Built-In',key='hardware')
        rows,_=await self.invoke('今天科技新闻',[[insurance,election,hardware]])
        self.assertEqual([row['url'] for row in rows],[hardware['url']])
