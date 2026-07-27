import asyncio

from config.database import AsyncSessionLocal, async_engine
from crud.conversation import create_conversation, get_conversations
from crud.message import create_message, get_messages


async def main():
    async with AsyncSessionLocal() as db:
        new_conversation = await create_conversation(
            db=db,
            user_id=10086,
            title="CRUD test conversation"
        )

        await create_message(
            db=db,
            conversation_id=new_conversation.id,
            role="user",
            content="What is JWT?"
        )
        await create_message(
            db=db,
            conversation_id=new_conversation.id,
            role="assistant",
            content="JWT is a token used to carry identity claims."
        )

        print("New conversation:", new_conversation.id, new_conversation.title)
        print("All conversations for user 10086:")
        conversations = await get_conversations(db=db, user_id=10086)
        for conversation in conversations:
            print(conversation.id, conversation.title)

        print("Messages in the new conversation:")
        messages = await get_messages(
            db=db,
            conversation_id=new_conversation.id
        )
        for message in messages:
            print(message.role, ":", message.content)

    await async_engine.dispose()


asyncio.run(main())
