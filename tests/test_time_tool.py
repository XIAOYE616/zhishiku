import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from services.time_tool import answer_simple_time_question


class TimeQuestionTests(unittest.TestCase):
    def test_spaced_current_time_question_uses_china_clock(self):
        fixed_time = datetime(2026, 10, 6, 14, 29, 19, tzinfo=ZoneInfo("Asia/Shanghai"))
        with patch("services.time_tool.get_current_time", return_value=fixed_time):
            answer = answer_simple_time_question("现在 几点了？")
        self.assertEqual(answer, "现在是北京时间 2026年10月06日 14:29:19，星期二。")

    def test_development_task_is_not_treated_as_a_time_question(self):
        self.assertIsNone(answer_simple_time_question("帮我写一个获取当前时间的函数"))



if __name__ == "__main__":unittest.main()
