"""Token-boundary and end-to-end context retention tests, without cloud calls."""
from types import SimpleNamespace as Obj
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from services import context_compressor as budget, chat_service as chat, token_counter


def history(count, text="fact " * 20):
    return [Obj(id=i + 1, role="user" if i % 2 == 0 else "assistant", content=text)
            for i in range(count)]


class TokenBudgetTests(TestCase):
    def test_offline_counter_uses_token_ids_for_chinese_english_and_code(self):
        tokenizer = token_counter._tokenizer()
        if tokenizer is None:
            self.skipTest("Run scripts/setup_chat_tokenizer.py to verify the official tokenizer")
        for text in ["中文连续输入测试。", "This is a token test.", "def f(x):\n    return x + 1", "", "🙂 中文 English"]:
            self.assertEqual(budget.estimate_tokens(text), len(tokenizer.encode(text, add_special_tokens=False).ids))

    def test_missing_counter_has_explicit_estimated_mode(self):
        with patch.object(token_counter, "_tokenizer", return_value=None):
            self.assertEqual(token_counter.counter_mode(), "estimated")
            self.assertGreater(token_counter.count_text_tokens("中文 token"), 0)

    def test_exact_threshold_triggers_but_one_token_below_does_not(self):
        messages = history(3)
        total = budget.message_tokens(messages)
        with patch.object(budget, "HISTORY_THRESHOLD", total + 1):
            self.assertEqual(budget.split_history(messages, None)[0], [])
        with patch.object(budget, "HISTORY_THRESHOLD", total):
            old, recent = budget.split_history(messages, None)
        self.assertEqual(old, messages[:2])
        self.assertEqual(recent, messages[2:])

    def test_system_and_evidence_tokens_can_trigger_compression(self):
        messages = history(9)
        self.assertEqual(budget.split_history(messages, None)[0], [])
        old, recent = budget.split_history(messages, None, extra_tokens=budget.HISTORY_THRESHOLD)
        self.assertEqual(old, messages[:-1])
        self.assertEqual(recent, messages[-1:])

    def test_summary_tokens_are_part_of_trigger(self):
        messages = history(9)
        summary = Obj(last_message_id=0, content="archived " * 500)
        with patch.object(budget, "HISTORY_THRESHOLD", budget.message_tokens(messages) + 100):
            self.assertTrue(budget.split_history(messages, summary)[0])

    def test_recent_history_has_no_six_turn_limit(self):
        messages = history(200)
        with patch.object(budget, "HISTORY_THRESHOLD", budget.message_tokens(messages) - 1), patch.object(budget, "RECENT_BUDGET", 3000):
            old, recent = budget.split_history(messages, None)
        self.assertTrue(old)
        self.assertGreater(len(recent), 12)
        self.assertLessEqual(budget.message_tokens(recent), 3000)
        self.assertEqual(old + recent, messages)
        self.assertEqual(recent[0].role, "user")
        self.assertEqual(old[-1].role, "assistant")

    def test_covered_history_is_not_summarized_twice(self):
        messages = history(9)
        summary = Obj(last_message_id=4, content="old summary")
        old, recent = budget.split_history(messages, summary, extra_tokens=budget.HISTORY_THRESHOLD)
        self.assertEqual([m.id for m in old + recent], [5, 6, 7, 8, 9])

    def test_single_current_question_is_never_cut(self):
        messages = history(1, "large " * 25000)
        old, recent = budget.split_history(messages, None)
        self.assertEqual(old, [])
        self.assertEqual(recent, messages)
        with self.assertRaises(HTTPException) as error:
            budget.enforce_budget([{"role": "user", "content": messages[0].content}])
        self.assertEqual(error.exception.status_code, 413)


class PreparedContextTests(IsolatedAsyncioTestCase):
    async def test_retrieval_pressure_compacts_history_and_preserves_evidence(self):
        messages = history(9, "old fact " * 200)
        context = [{"role": m.role, "content": m.content} for m in messages]
        evidence = {"role": "system", "content": "evidence " * 16000}
        prepared = [evidence] + context
        before = budget.message_tokens(prepared)
        self.assertGreater(before, chat.HISTORY_THRESHOLD)
        save = AsyncMock(side_effect=lambda db, cid, text, cursor: Obj(content=text, last_message_id=cursor))
        with patch.object(chat, "get_conversation_summary", AsyncMock(return_value=None)), patch.object(chat, "summarize_conversation", AsyncMock(return_value="压缩后的事实")), patch.object(chat, "save_conversation_summary", save):
            result = await chat.compact_prepared_context(Obj(), 1, messages, prepared, context)
        self.assertIs(result[0], evidence)
        self.assertEqual(result[-1], context[-1])
        self.assertLess(budget.message_tokens(result), before)
        save.assert_awaited_once()
        cursor = save.call_args.args[3]
        self.assertEqual(messages[cursor - 1].role, "assistant")

    async def test_low_usage_does_not_call_summary(self):
        messages = history(3)
        context = [{"role": m.role, "content": m.content} for m in messages]
        with patch.object(chat, "build_conversation_context", AsyncMock()) as build:
            result = await chat.compact_prepared_context(Obj(), 1, messages, context, context)
        self.assertIs(result, context)
        build.assert_not_awaited()

    async def test_failed_summary_keeps_context_and_records_failure(self):
        messages = history(9, "fact " * 1500)
        state = {}
        with patch.object(chat, "get_conversation_summary", AsyncMock(return_value=None)), patch.object(chat, "summarize_conversation", AsyncMock(side_effect=RuntimeError("timeout"))), patch.object(chat, "save_conversation_summary", AsyncMock()) as save:
            result = await chat.build_conversation_context(Obj(), 1, messages, additional_messages=[{"role": "system", "content": "extra " * 12000}], compression_status=state)
        self.assertEqual(result, [{"role": m.role, "content": m.content} for m in messages])
        self.assertTrue(state["failed"])
        save.assert_not_awaited()
        with patch.object(chat, "build_conversation_context", AsyncMock()) as build:
            self.assertIs(await chat.compact_prepared_context(Obj(), 1, messages, result, result, compression_status=state), result)
        build.assert_not_awaited()

    async def test_summary_save_failure_rolls_back_and_stops_safely(self):
        messages = history(9, "fact " * 1500)
        previous = Obj(content="原有摘要", last_message_id=2)
        db = Obj(rollback=AsyncMock())
        async def failed_save(*args):
            previous.content, previous.last_message_id = "未提交摘要", 8
            raise RuntimeError("database unavailable")
        with patch.object(chat, "get_conversation_summary", AsyncMock(return_value=previous)), patch.object(chat, "summarize_conversation", AsyncMock(return_value="新摘要")), patch.object(chat, "save_conversation_summary", AsyncMock(side_effect=failed_save)):
            with self.assertRaises(HTTPException) as error:
                await chat.build_conversation_context(db, 1, messages, additional_messages=[{"role": "system", "content": "extra " * 12000}])
        db.rollback.assert_awaited_once()
        self.assertEqual(error.exception.status_code, 503)

    async def test_summary_persists_without_deleting_original_messages(self):
        from sqlalchemy import select, func
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from models.user import Base, User
        from models.chat import Conversation, Message
        from models.conversation_summary import ConversationSummary
        from crud.message import get_messages
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=[
                    User.__table__, Conversation.__table__, Message.__table__, ConversationSummary.__table__]))
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            async with sessions() as db:
                db.add(User(userid=1, password="test"))
                db.add(Conversation(id=1, user_id=1, title="token test"))
                db.add_all([Message(id=m.id, conversation_id=1, role=m.role, content=m.content)
                            for m in history(9, "fact " * 1500)])
                await db.commit()
                rows = await get_messages(db, 1)
                with patch.object(chat, "summarize_conversation", AsyncMock(return_value="持久化摘要")):
                    result = await chat.build_conversation_context(db, 1, rows,
                        additional_messages=[{"role": "system", "content": "extra " * 12000}])
                saved = await db.get(ConversationSummary, 1)
                self.assertEqual(saved.content, "持久化摘要")
                self.assertEqual(saved.last_message_id % 2, 0)
                self.assertEqual(await db.scalar(select(func.count()).select_from(Message)), 9)
                self.assertEqual(result[-1]["content"], rows[-1].content)
        finally:
            await engine.dispose()

    async def test_oversize_summary_batches_are_bounded(self):
        messages = history(30, "fact " * 1500)
        summarizer = AsyncMock(return_value="累计事实")
        with patch.object(chat, "summarize_conversation", summarizer):
            result = await chat.summarize_history_in_batches(None, messages)
        self.assertEqual(result, "累计事实")
        self.assertGreater(summarizer.await_count, 1)
        covered = []
        for call in summarizer.call_args_list:
            self.assertLessEqual(budget.message_tokens(call.args[1]), 12000)
            covered.extend(call.args[1])
        self.assertEqual(covered, messages)

    async def test_bad_or_oversize_summary_is_not_published(self):
        for summary in ["", "fact " * 3000]:
            with self.subTest(summary_length=len(summary)), patch.object(chat, "summarize_conversation", AsyncMock(return_value=summary)):
                with self.assertRaises(ValueError):
                    await chat.summarize_history_in_batches(None, history(2))

    async def test_impossible_evidence_budget_stops_before_paid_summary(self):
        messages = history(3)
        context = [{"role": m.role, "content": m.content} for m in messages]
        prepared = [{"role": "system", "content": "evidence " * 26000}] + context
        with patch.object(chat, "build_conversation_context", AsyncMock()) as build:
            with self.assertRaises(HTTPException) as error:
                await chat.compact_prepared_context(Obj(), 1, messages, prepared, context)
        self.assertEqual(error.exception.status_code, 413)
        build.assert_not_awaited()
