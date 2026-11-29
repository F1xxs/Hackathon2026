import asyncio
import unittest

from backend.watchdog.hub import HintEventHub


class HintHubTests(unittest.IsolatedAsyncioTestCase):
    async def test_hub_filters_events_by_project_and_user(self) -> None:
        hub = HintEventHub()
        event = {"type": "tutor_hint", "project_id": "one"}
        async with (
            hub.subscribe("one", "owner") as owner,
            hub.subscribe("one", "other") as other_user,
            hub.subscribe("two", "owner") as other_project,
        ):
            hub.publish("one", "owner", event)
            assert await asyncio.wait_for(owner.get(), timeout=0.1) == event
            assert other_user.empty()
            assert other_project.empty()
