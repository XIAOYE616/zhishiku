"""Conservative token budgets and incremental compression of complete turns."""
import math
import os

INPUT_BUDGET = int(os.getenv('CHAT_INPUT_BUDGET', '24000'))
HISTORY_THRESHOLD = int(os.getenv('CHAT_HISTORY_THRESHOLD', '12000'))
RECENT_BUDGET = int(os.getenv('CHAT_RECENT_BUDGET', '8000'))
SUMMARY_BUDGET = 2000
RECENT_TURNS = 6


def estimate_tokens(text):
    # UTF-8/3 with 25% headroom: a conservative estimate, not a model tokenizer.
    return math.ceil(len((text or '').encode('utf-8')) / 3 * 1.25) + 8


def message_tokens(messages):
    return sum(estimate_tokens(m.get('content', '') if isinstance(m, dict) else m.content) for m in messages)


def turns(history):
    result = []
    for message in history:
        if message.role == 'user' or not result:
            result.append([])
        result[-1].append(message)
    return result


def split_history(history, summary):
    uncovered = [m for m in history if summary is None or m.id > summary.last_message_id]
    if message_tokens(uncovered) <= HISTORY_THRESHOLD:
        return [], uncovered
    groups, kept = turns(uncovered), []
    for group in reversed(groups):
        if kept and (len(kept) >= RECENT_TURNS or message_tokens(group + [m for g in kept for m in g]) > RECENT_BUDGET):
            break
        kept.insert(0, group)
    older = groups[:len(groups)-len(kept)]
    return [m for g in older for m in g], [m for g in kept for m in g]


def enforce_budget(messages):
    used = message_tokens(messages)
    if used > INPUT_BUDGET:
        from fastapi import HTTPException
        raise HTTPException(413, '本轮上下文过长，请缩短当前问题或拆分资料后重试；原始会话仍保留。')
    return used
