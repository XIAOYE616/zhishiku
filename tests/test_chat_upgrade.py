import unittest
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock,patch
from services.context_compressor import split_history,message_tokens
from services import chat_service as chat,knowledge_router as knowledge,llm
from schemas.chat import Chat


def messages(count,text='短消息'):
    return [Obj(id=i+1,role='user' if i%2==0 else 'assistant',content=text,sources_json=[]) for i in range(count)]


class ContextTests(unittest.TestCase):
    def test_many_short_messages_do_not_force_summary(self):
        history=messages(80)
        old,recent=split_history(history,None)
        self.assertEqual(old,[]);self.assertEqual(recent,history)

    def test_summary_covered_messages_never_reappear(self):
        history=messages(30);summary=Obj(last_message_id=20,content='以前的事实')
        old,recent=split_history(history,summary)
        self.assertEqual(old,[]);self.assertEqual([m.id for m in recent],list(range(21,31)))

    def test_long_turns_compress_at_whole_round_boundary(self):
        history=messages(17,'长内容'*1000)
        old,recent=split_history(history,None)
        self.assertTrue(old);self.assertEqual(recent[0].role,'user')
        self.assertEqual(recent[-1].id,17)
        self.assertEqual([m.id for m in old+recent],list(range(1,18)))


class ContextAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_nonstream_chat_uses_shared_context_and_retrieval(self):
        from routers import chat as route
        context=[{'role':'user','content':'hello'}]
        with patch.object(route,'prepare_chat',AsyncMock(return_value=(Obj(id=1),context,[],{},0))) as prepare,patch.object(route,'get_messages',AsyncMock(return_value=[Obj(id=4,role='user')])),patch.object(route,'ask_llm',AsyncMock(return_value='answer')),patch.object(route,'create_message',AsyncMock(return_value=Obj(id=5))):
            data=Chat(conversation_id=1,message='hello',knowledge_mode='off')
            result=await route.chat.__wrapped__(data,Obj(userid=1),Obj())
        prepare.assert_awaited_once()
        self.assertEqual(result['user_message_id'],4)
        self.assertEqual(result['answer'],'answer')

    async def test_failed_summary_keeps_original_and_does_not_advance_cursor(self):
        history=messages(17,'很长的内容'*400);summary=Obj(content='有效旧摘要',last_message_id=2)
        with patch.object(chat,'get_conversation_summary',AsyncMock(return_value=summary)),patch.object(chat,'summarize_conversation',AsyncMock(side_effect=RuntimeError())),patch.object(chat,'save_conversation_summary',AsyncMock()) as save:
            context=await chat.build_conversation_context(Obj(),1,history)
        save.assert_not_awaited();self.assertIn('有效旧摘要',context[0]['content'])
        self.assertEqual(len(context),16)

    async def test_web_search_preserves_prior_answers_and_summary(self):
        history=messages(3);context=[{'role':'system','content':'下面是此前对话的压缩摘要：偏好 Python'},{'role':'user','content':'我想关注芯片新闻'},{'role':'assistant','content':'之前讨论过芯片领域'},{'role':'user','content':'继续找新的'}]
        with patch.object(chat,'get_conversation_by_id',AsyncMock(return_value=Obj(id=1))),patch.object(chat,'resolve_scope',AsyncMock()),patch.object(chat,'require_local_llm',AsyncMock()),patch.object(chat,'get_messages',AsyncMock(return_value=history)),patch.object(chat,'create_message',AsyncMock()),patch.object(chat,'build_conversation_context',AsyncMock(return_value=context)),patch.object(chat,'search_with_context',AsyncMock(return_value=([{'title':'测试新闻','url':'https://example.com','content':'新信息'}],{'attempts':1,'searched':True,'query':'芯片新闻','enough':True}))):
            _,result,sources,_,_=await chat.prepare_chat(Chat(conversation_id=1,message='继续找新的',knowledge_mode='off',use_web=True),Obj(userid=1),Obj())
        self.assertTrue(any(m['role']=='assistant' for m in result))
        self.assertTrue(any('偏好 Python' in m['content'] for m in result))
        self.assertEqual(sources[0]['source_type'],'web')

    async def test_standalone_coding_and_greetings_skip_private_lookup(self):
        with patch.object(knowledge,'ask_llm',AsyncMock()) as model:
            for question in ['你好','谢谢','用 Python 写一个排序函数']:
                self.assertFalse((await knowledge.decide_knowledge(question,'auto',[],[]))[0])
        model.assert_not_awaited()

    async def test_document_followup_rewrites_query_using_context(self):
        prior=Obj(role='assistant',content='资料说明了部署流程',sources_json=[{'document_id':1}])
        with patch.object(knowledge,'ask_llm',AsyncMock(return_value='{"retrieve":true,"query":"项目手册中的部署流程"}')) as model:
            needed,query=await knowledge.decide_knowledge('继续解释这个流程','auto',[{'role':'assistant','content':prior.content}],[prior])
        self.assertTrue(needed);self.assertIn('部署',query);self.assertIn('资料说明了部署流程',str(model.call_args))

    async def test_irrelevant_or_invalid_evidence_produces_no_citations(self):
        for result in ['{"indices":[]}','{"indices":[true,-1,99,"0"]}']:
            with patch.object(knowledge,'ask_llm',AsyncMock(return_value=result)):
                self.assertEqual(await knowledge.select_evidence('天气',[{'content':'Python知识'}]),[])

    async def test_cloud_requests_have_no_ollama_options(self):
        response=Obj(choices=[Obj(message=Obj(content='云端回答'))])
        model=AsyncMock(return_value=response)
        with patch.object(llm,'LLM_PROVIDER','deepseek'),patch.object(llm.client.chat.completions,'create',model):
            self.assertEqual(await llm.ask_llm([{'role':'user','content':'你好'}],deep_mode=True),'云端回答')
        opts=model.call_args.kwargs['extra_body'];self.assertEqual(opts,{'thinking':{'type':'enabled'}})

    async def test_missing_key_does_not_check_or_fallback_to_ollama(self):
        with patch.object(llm,'LLM_PROVIDER','deepseek'),patch.object(llm,'DEEPSEEK_API_KEY',''),patch.object(llm.aiohttp,'ClientSession') as local:
            with self.assertRaises(llm.LocalLLMUnavailableError):await llm.ensure_local_llm_ready()
        local.assert_not_called()


if __name__=='__main__':unittest.main()
