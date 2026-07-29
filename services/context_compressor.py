from models.chat import Message
from models.conversation_summary import ConversationSummary


RECENT_MESSAGE_LIMIT = 8
COMPRESS_THRESHOLD = 12


def split_history(
    history: list[Message],
    summary: ConversationSummary | None
) -> tuple[list[Message], list[Message]]:
    if len(history) <= COMPRESS_THRESHOLD:
        return [], history

    recent_messages = history[-RECENT_MESSAGE_LIMIT:]
    old_messages = history[:-RECENT_MESSAGE_LIMIT]

    if summary is None:
        return old_messages, recent_messages

    messages_to_compress = [
        message
        for message in old_messages
        if message.id > summary.last_message_id
    ]

    return messages_to_compress, recent_messages
