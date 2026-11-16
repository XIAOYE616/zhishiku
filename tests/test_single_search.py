"""The public web path makes one search and no intermediate model calls."""
import asyncio
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock,patch
from services import single_search as search, tool_cache


def row(title='芯片研究进展',url='https://example.com/news'):
    return {'title':title,'url':url,'content':'提供给最终回答模型的检索资料。','published_date':'2026-11-16'}


class SingleSearchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.values={}
        async def get(key):return self.values.get(key)
        async def set_(key,value,ex):self.values[key]=value
        self.cache=Obj(get=AsyncMock(side_effect=get),set=AsyncMock(side_effect=set_))
        self.cache_patch=patch.object(tool_cache,'get_cache_client',return_value=self.cache)
        self.cache_patch.start()
    async def asyncTearDown(self):self.cache_patch.stop()

    async def test_one_search_and_no_intermediate_llm_or_language_retry(self):
        provider=AsyncMock(return_value=[row()])
        with patch('services.llm.ask_llm',AsyncMock(side_effect=AssertionError('No intermediate model calls'))):
            results,info=await search.search_with_context('看看今天的科技新闻',[{'role':'assistant','content':'不要覆盖当前问题'}],provider)
        provider.assert_awaited_once_with('看看今天的科技新闻')
        self.assertEqual(len(results),1);self.assertEqual(info['attempts'],1)
        self.assertEqual(info['assessment'],'basic_only')

    async def test_empty_results_and_failures_do_not_retry(self):
        provider=AsyncMock(return_value=[])
        results,info=await search.search_with_context('今天科技新闻',[],provider)
        provider.assert_awaited_once();self.assertEqual(results,[]);self.assertFalse(info['enough'])
        failed=AsyncMock(side_effect=search.WebSearchError('搜索接口暂不可用'))
        with self.assertRaises(search.WebSearchError):await search.search_with_context('今天新闻',[],failed)
        failed.assert_awaited_once()

    async def test_invalid_links_duplicates_and_malformed_sources_are_filtered_locally(self):
        provider=AsyncMock(return_value=[row(url='javascript:alert(1)'),row(url='https://example.com/a#first'),
            row(url='https://example.com/a#duplicate'),row(url='http://[bad'),row(title=''),None,{'title':5}])
        results,_=await search.search_with_context('科技新闻',[],provider)
        self.assertEqual([r['url'] for r in results],['https://example.com/a'])
        provider.assert_awaited_once()

    async def test_repeated_question_caches_only_search_evidence_for_same_account(self):
        provider=AsyncMock(return_value=[row()])
        first,one=await search.search_with_context('科技新闻',[{'role':'user','content':'私有历史A'}],provider,cache_scope=1)
        second,two=await search.search_with_context('科技新闻',[{'role':'user','content':'私有历史B'}],provider,cache_scope=1)
        self.assertEqual(first,second);self.assertFalse(one['cache_hit']);self.assertTrue(two['cache_hit'])
        self.assertEqual(two['attempts'],0);provider.assert_awaited_once()
        self.assertNotIn('私有历史',str(self.values))
        await search.search_with_context('科技新闻',[],provider,cache_scope=2)
        self.assertEqual(provider.await_count,2)

    async def test_parallel_queries_coalesce_and_empty_cache_is_short(self):
        async def results(*args):await asyncio.sleep(.02);return [row()]
        provider=AsyncMock(side_effect=results)
        await asyncio.gather(*(search.search_with_context('same',[],provider,cache_scope=1) for _ in range(5)))
        provider.assert_awaited_once()
        empty=AsyncMock(return_value=[])
        await search.search_with_context('empty',[],empty,cache_scope=1)
        self.assertEqual(self.cache.set.await_args.kwargs['ex'],15)

    async def test_scope_and_final_conversation_do_not_rewrite_the_public_question(self):
        provider=AsyncMock(return_value=[row()])
        await search.search_with_context('用英文给我今天的科技新闻',[{'role':'user','content':'前面是另一话题'}],provider)
        provider.assert_awaited_once_with('用英文给我今天的科技新闻')
