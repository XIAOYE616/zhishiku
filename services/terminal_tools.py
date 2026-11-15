"""Explicit, predictable search routing for the voice desktop."""
import re


def needs_web(text: str, mode: str = 'auto', history=None) -> bool:
    if mode == 'off':
        return False
    if mode == 'on':
        return True
    # Respect spoken opt-out; ordinary knowledge-library questions remain local.
    if re.search(r'不要联网|不用联网|别联网|只[查用看].{0,5}知识库', text):
        return False
    if history and re.search(r'它|他|她|这个|那个|这些|那些|刚才|上面|继续|还有|哪里|哪些地方',text):
        # Only the latest answered topic may carry search intent forward.
        last = next((m for m in reversed(history) if m.role=='assistant'),None)
        if last and any(isinstance(s,dict) and s.get('source_type')=='web' for s in (last.sources_json or [])):
            return True
    return bool(re.search(r'联网|上网|网上|搜索|新闻|资讯|最新|实时|天气|股价|汇率|热搜|最近.{0,8}(发布|进展|动态|消息)', text))
