import asyncio


class FakeBridgeSocket:
    def __init__(self) -> None:
        self.incoming: asyncio.Queue[str] = asyncio.Queue()
        self.outgoing: asyncio.Queue[str] = asyncio.Queue()

    async def receive_text(self) -> str:
        return await self.incoming.get()

    async def send_text(self, data: str) -> None:
        await self.outgoing.put(data)
