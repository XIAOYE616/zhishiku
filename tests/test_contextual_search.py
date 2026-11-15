import unittest
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch
from services import contextual_search as search, knowledge_router as knowledge
from services.terminal_tools import needs_web


def row(name):
    return {'title':name,'url':'https://example.com/'+name,'content':name+'举办城市与历届年份'}


class SearchContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_confirmation_question_uses_history_without_search(self):
        with patch.object(search,'ask_llm',AsyncMock()) as model:
            _,needed=await search.resolve_question('你刚才发的是哪些运动会的，是大冬会的吗？',[{'role':'assistant','content':'大学生冬季运动会的举办城市'},{'role':'user','content':'你刚才发的是哪些运动会的，是大冬会的吗？'}])
        self.assertFalse(needed);model.assert_not_awaited()

    async def test_followup_rewrite_preserves_event_and_year(self):
        context=[{'role':'user','content':'2027年世界大学生冬季运动会'}, {'role':'assistant','content':'讨论大冬会'}, {'role':'user','content':'它在哪里举办？'}]
        with patch.object(search,'ask_llm',AsyncMock(return_value='{"query":"2027年世界大学生冬季运动会 举办城市","search":true}')) as model:
            query,needed=await search.resolve_question('它在哪里举办？',context)
        self.assertIn('2027',query);self.assertIn('大学生冬季',query);self.assertTrue(needed)
        self.assertIn('2027年世界大学生冬季运动会',str(model.call_args))

    async def test_irrelevant_results_retry_and_only_attach_valid_sources(self):
        provider=AsyncMock(side_effect=[[row('冬奥会')],[row('世界大学生冬季运动会')]])
        with patch.object(search,'resolve_question',AsyncMock(return_value=('世界大学生冬季运动会历届举办地',True))),patch.object(search,'ask_llm',AsyncMock(side_effect=['{"indices":[],"enough":false,"retry_query":"FISU Winter Universiade host cities history"}','{"indices":[1],"enough":true,"retry_query":""}'])):
            results,info=await search.search_with_context('这个运动会哪些地方举办过',[],provider)
        self.assertEqual(provider.await_count,2);self.assertEqual(results,[row('世界大学生冬季运动会')]);self.assertTrue(info['enough'])

    async def test_meta_followup_does_not_repeat_network_search(self):
        provider=AsyncMock()
        with patch.object(search,'resolve_question',AsyncMock(return_value=('确认刚才列表主题',False))):
            results,info=await search.search_with_context('你刚才发的是大冬会吗',[],provider)
        provider.assert_not_awaited();self.assertEqual(results,[]);self.assertFalse(info['searched'])

    async def test_retry_failure_retains_verified_partial_evidence(self):
        provider=AsyncMock(side_effect=[[row('大冬会')],search.WebSearchError('offline')])
        with patch.object(search,'resolve_question',AsyncMock(return_value=('大冬会历届举办地',True))),patch.object(search,'judge_results',AsyncMock(return_value=([row('大冬会')],False,'大冬会全部历届城市'))):
            results,info=await search.search_with_context('哪些地方举办过',[],provider)
        self.assertEqual(len(results),1);self.assertFalse(info['enough'])

    async def test_relevance_failure_does_not_attach_unverified_sources(self):
        with patch.object(search,'resolve_question',AsyncMock(return_value=('大学生冬季运动会',True))),patch.object(search,'judge_results',AsyncMock(side_effect=ValueError())):
            results,_=await search.search_with_context('它在哪举办',[],AsyncMock(return_value=[row('奥运会')]))
        self.assertEqual(results,[])

    async def test_web_citations_are_not_private_document_memory(self):
        history=[Obj(role='assistant',content='来自网页',sources_json=[{'source_type':'web','url':'https://example.com'}])]
        with patch.object(knowledge,'ask_llm',AsyncMock(side_effect=TimeoutError())):
            needed,_=await knowledge.decide_knowledge('继续看这个比赛','auto',[],history)
        self.assertFalse(needed)

    async def test_misleading_old_answer_does_not_force_private_lookup(self):
        history=[Obj(role='assistant',content='以下是知识库里的赛事资料',sources_json=[{'source_type':'web'}])]
        with patch.object(knowledge,'ask_llm',AsyncMock(return_value='{"retrieve":true,"query":"赛事"}')) as model:
            needed,_=await knowledge.decide_knowledge('它在哪里举行','auto',[],history)
        self.assertFalse(needed);model.assert_not_awaited()

    async def test_required_private_followup_rewrites_instead_of_using_bare_question(self):
        with patch.object(knowledge,'ask_llm',AsyncMock(return_value='{"retrieve":false,"query":"部署手册中的容器启动步骤"}')):
            needed,query=await knowledge.decide_knowledge('那份文档怎么启动','required',[],[])
        self.assertTrue(needed);self.assertIn('部署手册',query)

    def test_hardware_followup_inherits_web_but_respects_off_and_new_topic(self):
        history=[Obj(role='assistant',sources_json=[{'source_type':'web'}])]
        self.assertTrue(needs_web('它在哪里举办','auto',history))
        self.assertFalse(needs_web('它在哪里举办','off',history))
        self.assertFalse(needs_web('不用联网，解释一下它','auto',history))
        self.assertFalse(needs_web('写一个Python排序函数','auto',history))


if __name__=='__main__':unittest.main()
