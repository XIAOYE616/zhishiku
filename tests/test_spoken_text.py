import unittest
import numpy as np
from unittest.mock import Mock, patch
from services.spoken_text import spoken_text
from services.xiaozhi_audio import Utterance


class SpokenTextTests(unittest.TestCase):
    def test_markdown_is_readable_without_heading_and_format_symbols(self):
        original='### 今日计划\n\n**先学 Python**，再看[说明](https://example.com)。[1]\n- 做练习\n> 保留重点\n`FastAPI` 很实用。'
        cleaned=spoken_text(original)
        for marker in ('###','**','[1]','https://','`','>'):
            self.assertNotIn(marker,cleaned)
        for content in ('今日计划','先学 Python','说明','做练习','保留重点','FastAPI'):
            self.assertIn(content,cleaned)
        self.assertIn('###',original)

    def test_table_and_fence_markers_are_not_spoken(self):
        cleaned=spoken_text('| 项目 | 时间 |\n| --- | --- |\n| 学习 | 上午 |\n```python\nprint(1)\n```')
        self.assertNotIn('|',cleaned);self.assertNotIn('---',cleaned);self.assertNotIn('```',cleaned)
        self.assertIn('学习',cleaned);self.assertIn('print(1)',cleaned)

    def test_code_language_name_is_not_removed_from_sentence(self):
        self.assertIn('C#',spoken_text('我使用 C# 开发。'))

    def test_continuous_speech_can_exceed_twenty_seconds(self):
        recording=Utterance()
        sound=np.full(960,2000,dtype='<i2').tobytes()
        for _ in range(400):self.assertFalse(recording.feed(sound))
        self.assertGreater(len(recording.data),640000)
        for _ in range(19):self.assertFalse(recording.feed(bytes(1920)))
        self.assertTrue(recording.feed(bytes(1920)))

    def test_safety_guard_rejects_instead_of_submitting_truncated_question(self):
        recording=Utterance();recording.data=bytearray(32000*Utterance.MAX_SECONDS)
        with self.assertRaisesRegex(ValueError,'未提交'):recording.feed(b'\0\0')

    def test_native_device_vad_owns_endpointing(self):
        recording=Utterance(stop_on_silence=False)
        self.assertFalse(recording.feed(np.full(16000,2000,dtype='<i2').tobytes()))
        self.assertFalse(recording.feed(bytes(16000*2*3)))

    def test_server_vad_can_finish_when_device_speech_state_is_stuck(self):
        recording=Utterance(robust_vad=True)
        recording.vad=Mock()
        recording.vad.is_speech.side_effect=[True]*10+[False]*50
        # Irregular packet sizes still produce exact 30 ms detector frames.
        raw=bytes(960*60)
        finished=False
        for offset in range(0,len(raw),1700):finished=recording.feed(raw[offset:offset+1700])
        self.assertTrue(finished);self.assertTrue(recording.spoken)
        self.assertEqual(recording.frames,60)

    def test_noise_only_does_not_create_a_question(self):
        recording=Utterance(robust_vad=True)
        recording.vad=Mock();recording.vad.is_speech.return_value=False
        with self.assertRaisesRegex(ValueError,'人声'):recording.feed(bytes(32000*8))

    def test_brief_noise_spikes_do_not_hold_neural_endpoint_open(self):
        with patch('services.voice_activity.NeuralVoiceActivity') as detector:
            detector.return_value.is_speech.side_effect = [True]*8 + ([False]*8+[True])*5
            recording=Utterance(neural_vad=True)
            ended=False
            for _ in range(53):
                ended=recording.feed(bytes(1024))
                if ended:break
            self.assertTrue(ended)
            self.assertLessEqual(len(recording.data)/32000,1.8)

    def test_sustained_neural_speech_resets_pause(self):
        with patch('services.voice_activity.NeuralVoiceActivity') as detector:
            detector.return_value.is_speech.side_effect = [True]*8+[False]*30+[True]*6+[False]*40
            recording=Utterance(neural_vad=True)
            for _ in range(83):self.assertFalse(recording.feed(bytes(1024)))
            self.assertTrue(recording.feed(bytes(1024)))

    def test_neural_noise_without_speech_is_rejected(self):
        with patch('services.voice_activity.NeuralVoiceActivity') as detector:
            detector.return_value.is_speech.return_value=False
            recording=Utterance(neural_vad=True)
            with self.assertRaisesRegex(ValueError,'人声'):recording.feed(bytes(32000*8))


if __name__=='__main__':unittest.main()
