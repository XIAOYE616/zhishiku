from datetime import datetime
import re
from zoneinfo import ZoneInfo


CHINA_TIMEZONE = ZoneInfo("Asia/Shanghai")


def get_current_time() -> datetime:
    return datetime.now(CHINA_TIMEZONE)


def answer_simple_time_question(message: str) -> str | None:
    """对明确询问当前时间或日期的短问题，直接用本机时钟作答。"""
    question = re.sub(r"[\s，。？！?!,.、]+", "", message).strip()
    for prefix in ("请告诉我", "麻烦告诉我", "帮我查一下", "查询一下", "请问"):
        if question.startswith(prefix):
            question = question[len(prefix):]
            break

    time_question = re.fullmatch(
        r"(?:现在|当前|此刻|北京时间|中国时间)?(?:是)?"
        r"(?:几点(?:钟)?(?:了)?|几时|什么时间|时间(?:是多少|是什么)?)(?:呢)?",
        question,
    )
    date_question = re.fullmatch(
        r"(?:今天|今日|现在)?(?:是)?"
        r"(?:几月几(?:日|号)|几号|什么日期|什么日子|日期(?:是多少|是什么)?|星期几|周几)(?:呢)?",
        question,
    )
    if not time_question and not date_question:
        return None

    now = get_current_time()
    weekday = "一二三四五六日"[now.weekday()]
    return f"现在是北京时间 {now:%Y年%m月%d日 %H:%M:%S}，星期{weekday}。"
