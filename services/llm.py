import os

from dotenv import load_dotenv
from openai import AsyncOpenAI


load_dotenv()

client = AsyncOpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),  #读取你的 API Key
    base_url="https://api.deepseek.com" #路由地址
)

FLASH_MODEL = "deepseek-v4-flash"
DEEP_MODEL = "deepseek-v4-pro"

SYSTEM_PROMPT = "你的名字叫小智。回答简洁、准确、利落，优先帮助用户理解和解决问题。"
DEEP_SYSTEM_PROMPT = (
    f"{SYSTEM_PROMPT}"
    "遇到复杂问题时，请在内部充分分析，再给出结构清晰、可执行的最终答案。"
    "不要输出内部推理过程。"
)


async def ask_llm(messages: list[dict], model: str = FLASH_MODEL) -> str:
    response = await client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": DEEP_SYSTEM_PROMPT if model == DEEP_MODEL else SYSTEM_PROMPT
            },
            *messages #它会把 messages 列表里的每一项展开，发送给 DeepSeek。模型因此能看到整段聊天记录。
        ],
    )

    return response.choices[0].message.content


#流式回答
async def stream_llm(messages: list[dict], model: str = FLASH_MODEL):
    response = await client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": DEEP_SYSTEM_PROMPT if model == DEEP_MODEL else SYSTEM_PROMPT
            },
            *messages
        ],
        stream=True
    )

    async for chunk in response:  #从response里拿数据给chunk
        content = chunk.choices[0].delta.content     #处理数据

        if content:  #有数据输出数据
            yield content
