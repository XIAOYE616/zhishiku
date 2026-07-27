from datetime import datetime
from zoneinfo import ZoneInfo


CHINA_TIMEZONE = ZoneInfo("Asia/Shanghai")


def get_current_time() -> datetime:
    return datetime.now(CHINA_TIMEZONE)
