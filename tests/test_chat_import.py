"""聊天记录导入解析器的单元测试(纯逻辑,不需要数据库)。

运行:.\.venv311\Scripts\python.exe -m unittest tests.test_chat_import -q
"""
import json
import unittest

from services.chat_import import (
    ROLE_ASSISTANT,
    ROLE_USER,
    parse_chat,
    parse_json_chat,
    parse_text_chat,
    to_markdown,
)
from services.document_structure import blocks_from_text
from services.chunking import chunk_blocks


class TextChatTest(unittest.TestCase):
    def test_roles_and_timestamps(self):
        text = (
            "[2026-11-13 20:01:03] 用户: 检索为什么不准\n"
            "[2026-11-13 20:01:10] 豆包: 可能是切分把语义切断了。\n"
            "另外关键词检索用的是 LIKE。\n"
            "用户: 那怎么改\n"
        )
        conversations = parse_text_chat(text)
        self.assertEqual(len(conversations), 1)
        turns = conversations[0].turns
        self.assertEqual([t.role for t in turns], [ROLE_USER, ROLE_ASSISTANT, ROLE_USER])
        self.assertEqual(turns[0].ts, "2026-11-13 20:01:03")
        # 没有角色行时并入上一条
        self.assertIn("LIKE", turns[1].text)
        self.assertEqual(turns[1].role, ROLE_ASSISTANT)

    def test_markdown_heading_becomes_title(self):
        text = "# 关于检索\n\n用户: 你好\n豆包: 你好呀\n"
        conversation = parse_text_chat(text)[0]
        self.assertEqual(conversation.title, "关于检索")
        self.assertEqual(len(conversation.turns), 2)

    def test_unknown_colon_line_is_not_a_turn(self):
        text = "用户: 请问\n注意: 这一行不是角色\n豆包: 明白\n"
        turns = parse_text_chat(text)[0].turns
        self.assertEqual(len(turns), 2)
        self.assertIn("注意", turns[0].text)

    def test_empty_text(self):
        self.assertEqual(parse_text_chat(""), [])


class JsonChatTest(unittest.TestCase):
    def test_simple_messages_list(self):
        payload = {
            "title": "检索排查",
            "messages": [
                {"role": "user", "content": "检索为什么不准"},
                {"role": "assistant", "content": "切分太粗"},
            ],
        }
        conversations = parse_json_chat(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(len(conversations), 1)
        self.assertEqual(conversations[0].title, "检索排查")
        self.assertEqual(len(conversations[0].turns), 2)

    def test_conversations_wrapper(self):
        payload = {
            "conversations": [
                {"title": "A", "messages": [{"role": "user", "content": "一"}]},
                {"title": "B", "messages": [{"role": "user", "content": "二"}]},
            ]
        }
        conversations = parse_json_chat(json.dumps(payload, ensure_ascii=False))
        self.assertEqual([c.title for c in conversations], ["A", "B"])

    def test_chatgpt_mapping_export(self):
        payload = [
            {
                "title": "ChatGPT 会话",
                "mapping": {
                    "a": {
                        "message": {
                            "author": {"role": "user"},
                            "content": {"content_type": "text", "parts": ["你好"]},
                            "create_time": 1731500000,
                        }
                    },
                    "b": {
                        "message": {
                            "author": {"role": "assistant"},
                            "content": {"content_type": "text", "parts": ["你好,有什么可以帮你"]},
                            "create_time": 1731500005,
                        }
                    },
                },
            }
        ]
        conversations = parse_json_chat(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(len(conversations), 1)
        self.assertEqual(conversations[0].title, "ChatGPT 会话")
        self.assertEqual(len(conversations[0].turns), 2)
        self.assertTrue(conversations[0].turns[0].ts.startswith("2024-"))

    def test_generic_nested_scan(self):
        payload = {"data": {"chat": {"list": [
            {"speaker": "豆包", "text": "在的"},
            {"speaker": "我", "text": "帮我看段代码"},
        ]}}}
        conversations = parse_json_chat(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(len(conversations), 1)
        self.assertEqual(conversations[0].turns[0].role, ROLE_ASSISTANT)


class MarkdownTest(unittest.TestCase):
    def test_markdown_is_chunkable_and_keeps_roles(self):
        conversations = parse_text_chat("用户: 检索为什么不准\n豆包: 切分太粗,关键词用 LIKE\n")
        markdown = to_markdown(conversations[0])
        self.assertIn("# 豆包会话", markdown)
        self.assertIn("**用户**", markdown)

        chunks = chunk_blocks(blocks_from_text(markdown), "豆包会话.md")
        joined = "\n".join(chunk.text for chunk in chunks)
        self.assertIn("用户", joined)
        self.assertIn("豆包", joined)
        # 角色标签不能被误判成标题,否则每轮都会碎成一个块
        self.assertFalse(any(chunk.heading_path.endswith("**用户**") for chunk in chunks))


class ParseChatTest(unittest.TestCase):
    def test_txt_file_roundtrip(self):
        conversations = parse_chat("用户: 你好\n豆包: 你好\n".encode("utf-8"), "豆包.txt")
        self.assertEqual(len(conversations), 1)
        self.assertEqual(conversations[0].plain_title(), "你好")

    def test_html_file(self):
        raw = "<html><body><p>用户: 你好</p><p>豆包: 在的</p></body></html>"
        conversations = parse_chat(raw.encode("utf-8"), "分享.html")
        self.assertEqual(len(conversations), 1)
        self.assertEqual(len(conversations[0].turns), 2)

    def test_gbk_text_is_decoded(self):
        conversations = parse_chat("用户: 中文\n豆包: 收到\n".encode("gb18030"), "old.txt")
        self.assertEqual(len(conversations), 1)

    def test_garbage_returns_empty(self):
        self.assertEqual(parse_chat(b"\x00\x01\x02binary", "x.bin"), [])


if __name__ == "__main__":
    unittest.main()
