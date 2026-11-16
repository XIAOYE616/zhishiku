"""Application budgets; reserve output space separately for each provider."""
import os
from dotenv import load_dotenv
load_dotenv()

PROVIDER = os.getenv('LLM_PROVIDER', 'deepseek').strip().lower()
CONTEXT_WINDOW = int(os.getenv('LOCAL_LLM_NUM_CTX', '8192') if PROVIDER == 'ollama' else os.getenv('CHAT_CONTEXT_WINDOW', '32768'))
SAFETY_TOKENS = int(os.getenv('CHAT_TOKEN_SAFETY', '256'))
OUTPUT_BUDGET = min(int(os.getenv('CHAT_OUTPUT_BUDGET', str(min(8192, CONTEXT_WINDOW // 4)))), CONTEXT_WINDOW // 2)
INPUT_BUDGET = min(int(os.getenv('CHAT_INPUT_BUDGET', '24000')), CONTEXT_WINDOW - OUTPUT_BUDGET - SAFETY_TOKENS)
if CONTEXT_WINDOW < 1024 or OUTPUT_BUDGET < 128 or INPUT_BUDGET < 256 or SAFETY_TOKENS < 0:
    raise ValueError('模型上下文配置无效：需要为输入、输出及安全余量分别预留空间')


def output_limit(requested):
    return min(requested, OUTPUT_BUDGET)
