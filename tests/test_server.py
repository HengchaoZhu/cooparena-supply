"""Local-only server integration tests. No model or external service required."""
import asyncio
import unittest
from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer
from teammate_lab.server import ROOM, make_app


class LocalGame(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = make_app()
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_reject_other_origins(self):
        for origin in (None, "https://invalid.example"):
            with self.assertRaises(WSServerHandshakeError) as error:
                await self.client.ws_connect("/ws", origin=origin)
            self.assertEqual(error.exception.status, 403)

    async def test_play_and_reset(self):
        page = await self.client.get("/")
        self.assertIn("CoopArena", await page.text())
        ws = await self.client.ws_connect("/ws", origin=str(self.client.make_url("/")).rstrip("/"))
        self.assertEqual((await ws.receive_json())["type"], "hello")
        await ws.send_json({"type": "say", "text": "follow me"})
        async with asyncio.timeout(5):
            while True:
                msg = await ws.receive_json()
                if msg.get("who") == "mate" and "ok" in msg:
                    self.assertTrue(msg["ok"])
                    break
            self.assertEqual(self.app[ROOM].telemetry()["plans"], 1)
            await ws.send_json({"type": "reset"})
            while (await ws.receive_json())["type"] != "reset":
                pass
            self.assertEqual(self.app[ROOM].telemetry()["plans"], 0)
        await ws.close()
