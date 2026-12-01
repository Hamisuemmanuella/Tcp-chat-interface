import asyncio
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import websockets


ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://localhost:8000"


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class WebClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        temporary_root = Path(self.temporary_directory.name)
        self.port = available_port()
        environment = dict(os.environ)
        environment.update({
            "CHAT_DB_PATH": str(temporary_root / "chat.sqlite3"),
            "VOICE_NOTE_DIR": str(temporary_root / "voice_notes"),
            "WS_HOST": "127.0.0.1",
            "WS_PORT": str(self.port),
            "ALLOWED_ORIGINS": ORIGIN,
        })
        self.process = subprocess.Popen(
            [sys.executable, str(ROOT / "web_client.py")],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.sockets = []
        self.alice = await self.connect()

    async def asyncTearDown(self):
        for websocket in self.sockets:
            await websocket.close()
        self.process.terminate()
        await asyncio.to_thread(self.process.wait, timeout=5)
        self.temporary_directory.cleanup()

    async def connect(self):
        deadline = asyncio.get_running_loop().time() + 10
        while asyncio.get_running_loop().time() < deadline:
            if self.process.poll() is not None:
                self.fail("WebSocket service exited during startup.")
            try:
                websocket = await websockets.connect(
                    f"ws://127.0.0.1:{self.port}",
                    origin=ORIGIN,
                )
                self.sockets.append(websocket)
                return websocket
            except OSError:
                await asyncio.sleep(0.1)
        self.fail("WebSocket service did not become ready.")

    async def receive(self, websocket):
        return json.loads(await asyncio.wait_for(websocket.recv(), timeout=5))

    async def register(self, websocket, username):
        await websocket.send(json.dumps({
            "type": "register",
            "username": username,
            "password": f"valid-password-{username}",
        }))
        return await self.receive(websocket)

    async def test_private_group_text_and_voice_note_flow(self):
        self.assertEqual((await self.register(self.alice, "alice"))["type"], "auth_ok")
        bob = await self.connect()
        self.assertEqual((await self.register(bob, "bob"))["type"], "auth_ok")
        outsider = await self.connect()
        outsider_auth = await self.register(outsider, "outsider")
        self.assertEqual(outsider_auth["groups"], [])

        await self.alice.send(json.dumps({
            "type": "create_group",
            "name": "Friends",
            "members": ["bob"],
        }))
        alice_group = await self.receive(self.alice)
        bob_group = await self.receive(bob)
        group_id = alice_group["group"]["id"]
        self.assertEqual(alice_group["type"], "group_added")
        self.assertEqual(bob_group["type"], "group_added")

        await self.alice.send(json.dumps({
            "type": "message",
            "group_id": group_id,
            "text": "Hello group",
        }))
        for websocket in (self.alice, bob):
            message = await self.receive(websocket)
            self.assertEqual(message["type"], "message")
            self.assertEqual(message["message"]["text"], "Hello group")

        audio = b"sample voice data"
        await self.alice.send(json.dumps({
            "type": "voice_note",
            "group_id": group_id,
            "mime_type": "audio/webm",
            "duration": 2,
            "audio": base64.b64encode(audio).decode("ascii"),
        }))
        voice_messages = [
            await self.receive(self.alice),
            await self.receive(bob),
        ]
        voice_note = voice_messages[0]["message"]
        self.assertEqual(voice_note["type"], "voice_note")

        await bob.send(json.dumps({
            "type": "history",
            "group_id": group_id,
        }))
        history = await self.receive(bob)
        self.assertEqual(len(history["messages"]), 2)

        await bob.send(json.dumps({
            "type": "get_voice_note",
            "message_id": voice_note["id"],
        }))
        downloaded = await self.receive(bob)
        self.assertEqual(
            base64.b64decode(downloaded["audio"]),
            audio,
        )

        await outsider.send(json.dumps({
            "type": "history",
            "group_id": group_id,
        }))
        denied = await self.receive(outsider)
        self.assertEqual(denied["type"], "error")
        self.assertIn("not a member", denied["text"])


if __name__ == "__main__":
    unittest.main()
