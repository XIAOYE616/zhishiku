"""结构解析与切分的单元测试(纯逻辑,不需要数据库和模型)。

运行:.\.venv311\Scripts\python.exe -m unittest tests.test_chunking -q
"""
import unittest

from services.chunking import chunk_blocks
from services.document_structure import (
    CODE,
    HEADING,
    TURN,
    blocks_from_text,
    blocks_from_turns,
)


MARKDOWN = """# 智识库

## 检索链路

检索分两路:向量召回和关键词召回,再用 RRF 融合。
RRF 只看排名,不需要归一化分数。

## 切分策略

旧实现是五百字定长切分。

### 表格

| 字段 | 含义 |
| --- | --- |
| heading_path | 章节路径 |
"""


class StructureTest(unittest.TestCase):
    def test_markdown_headings_are_detected(self):
        blocks = blocks_from_text(MARKDOWN)
        headings = [(b.level, b.text) for b in blocks if b.kind == HEADING]
        self.assertEqual(
            headings,
            [(1, "智识库"), (2, "检索链路"), (2, "切分策略"), (3, "表格")],
        )

    def test_plain_text_paragraphs_split_on_blank_lines(self):
        blocks = blocks_from_text("第一段内容。\n\n第二段内容。")
        self.assertEqual([b.kind for b in blocks], ["paragraph", "paragraph"])
        self.assertEqual([b.text for b in blocks], ["第一段内容。", "第二段内容。"])

    def test_code_fence_kept_as_one_block(self):
        blocks = blocks_from_text("说明\n\n```python\nprint(1)\nprint(2)\n```\n\n结尾")
        code = [b for b in blocks if b.kind == CODE]
        self.assertEqual(len(code), 1)
        self.assertIn("print(2)", code[0].text)

    def test_plain_text_short_title_is_promoted(self):
        blocks = blocks_from_text("安装步骤\n\n先装 Python,再装依赖。")
        self.assertEqual(blocks[0].kind, HEADING)


class ChunkingTest(unittest.TestCase):
    def test_heading_path_recorded(self):
        chunks = chunk_blocks(blocks_from_text(MARKDOWN), "设计.md")
        paths = [c.heading_path for c in chunks]
        self.assertIn("智识库 › 检索链路", paths)
        self.assertIn("智识库 › 切分策略 › 表格", paths)

    def test_embed_text_carries_context_but_text_does_not(self):
        chunks = chunk_blocks(blocks_from_text(MARKDOWN), "设计.md")
        first = chunks[0]
        self.assertTrue(first.embed_text.startswith("《设计.md › 智识库 › 检索链路》"))
        self.assertNotIn("设计.md", first.text)

    def test_chunks_within_max_size(self):
        text = "。".join(["这是一个比较长的句子用来测试切分不会超过上限"] * 200)
        chunks = chunk_blocks(blocks_from_text(text), "长文.txt")
        self.assertGreater(len(chunks), 3)
        self.assertLessEqual(max(len(c.text) for c in chunks), 520)

    def test_offsets_are_ordered(self):
        chunks = chunk_blocks(blocks_from_text(MARKDOWN), "设计.md")
        starts = [c.char_start for c in chunks]
        self.assertEqual(starts, sorted(starts))
        self.assertTrue(all(c.char_end > c.char_start for c in chunks))

    def test_empty_input(self):
        self.assertEqual(chunk_blocks([], "空"), [])

    def test_overlap_repeats_tail_between_chunks(self):
        para = "第一句讲检索,第二句讲重排,第三句讲缓存,第四句讲切片。"
        text = "\n\n".join([para] * 8)
        chunks = chunk_blocks(
            blocks_from_text(text), "重叠.txt", target=120, overlap=30
        )
        self.assertGreater(len(chunks), 2)
        self.assertIn(chunks[0].text[-10:], chunks[1].text)

    def test_chat_turns_keep_role_labels(self):
        chunks = chunk_blocks(
            blocks_from_turns(
                [
                    {"role": "user", "text": "检索为什么不准"},
                    {"role": "assistant", "text": "因为切分把语义切断了。"},
                ]
            ),
            "豆包-检索",
        )
        self.assertEqual(len(chunks), 1)
        self.assertIn("用户:", chunks[0].text)
        self.assertIn("AI:", chunks[0].text)
        self.assertEqual(chunks[0].token_count > 0, True)

    def test_turn_blocks_keep_role_field(self):
        blocks = blocks_from_turns([{"role": "user", "text": "你好"}])
        self.assertEqual(blocks[0].kind, TURN)
        self.assertEqual(blocks[0].role, "user")


if __name__ == "__main__":
    unittest.main()
