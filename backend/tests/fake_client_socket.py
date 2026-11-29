import asyncio


class FakeClientSocket:
    def __init__(self) -> None:
        self.incoming: asyncio.Queue[str] = asyncio.Queue()
        self.outgoing: asyncio.Queue[str] = asyncio.Queue()

    def __aiter__(self) -> "FakeClientSocket":
        return self

    async def __anext__(self) -> str:
        return await self.incoming.get()

    async def send(self, data: str) -> None:
        await self.outgoing.put(data)
