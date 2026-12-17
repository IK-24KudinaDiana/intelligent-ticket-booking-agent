import asyncio

from app.ui_messages import clear_chat_history


class _FakeBot:
    def __init__(self) -> None:
        self.batches: list[list[int]] = []

    async def delete_messages(self, chat_id: int, message_ids: list[int]) -> bool:
        self.batches.append(list(message_ids))
        return True


def test_clear_chat_history_deletes_in_batches_of_100():
    bot = _FakeBot()
    asyncio.run(clear_chat_history(bot, chat_id=5, up_to_message_id=250, limit=200))
    assert sorted(len(batch) for batch in bot.batches) == [100, 100]
    deleted = sorted(message_id for batch in bot.batches for message_id in batch)
    assert deleted[0] == 51
    assert deleted[-1] == 250
    assert len(deleted) == 200
    assert bot.batches[0][0] == 250


def test_clear_chat_history_keeps_a_short_range_in_one_batch():
    bot = _FakeBot()
    asyncio.run(clear_chat_history(bot, chat_id=5, up_to_message_id=30, limit=200))
    assert len(bot.batches) == 1
    assert bot.batches[0] == list(range(30, 0, -1))
