import unittest
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch
from services import contextual_search as search, knowledge_router as knowledge
from services.terminal_tools import needs_web


def row(name):
    return {'title':name,'url':'https://example.com/'+name,'content':name+'举办城市与历届年份'}


class SearchContextTests(unittest.IsolatedAsyncioTestCase):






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
