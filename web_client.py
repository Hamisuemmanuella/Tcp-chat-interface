import asyncio
import base64
import binascii
import json
import os
import sqlite3

from botocore.exceptions import BotoCoreError
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

import chat_store


WS_HOST = os.getenv("WS_HOST", "127.0.0.1")
WS_PORT = int(os.getenv("WS_PORT", "8765"))
MAX_MESSAGE_SIZE = 8 * 1024 * 1024
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if origin.strip()
]

connections = {}
connections_lock = asyncio.Lock()


async def send_json(websocket, send_lock, payload):
    async with send_lock:
        await websocket.send(json.dumps(payload))


async def send_user(user_id, payload):
    async with connections_lock:
        recipients = list(connections.get(user_id, {}).items())

    results = await asyncio.gather(
        *(
            send_json(websocket, send_lock, payload)
            for websocket, send_lock in recipients
        ),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            print(f"Could not deliver a group update: {result}")


async def send_group(group_id, payload):
    member_ids = await asyncio.to_thread(chat_store.group_member_ids, group_id)
    await asyncio.gather(
        *(send_user(member_id, payload) for member_id in member_ids)
    )


async def handle_browser(websocket):
    user = None
    send_lock = asyncio.Lock()

    try:
        async for raw_message in websocket:
            try:
                payload = json.loads(raw_message)
            except (json.JSONDecodeError, UnicodeDecodeError):
                await send_json(
                    websocket,
                    send_lock,
                    {"type": "error", "text": "Invalid JSON message."},
                )
                continue

            if not isinstance(payload, dict):
                await send_json(
                    websocket,
                    send_lock,
                    {"type": "error", "text": "Invalid message format."},
                )
                continue

            if user is None:
                user = await authenticate_browser(websocket, send_lock, payload)
                continue

            await handle_authenticated_message(
                websocket,
                send_lock,
                user,
                payload,
            )

    except ConnectionClosed:
        pass
    except OSError as error:
        print(f"WebSocket connection error: {error}")
    finally:
        if user is not None:
            async with connections_lock:
                user_connections = connections.get(user["id"], {})
                user_connections.pop(websocket, None)
                if not user_connections:
                    connections.pop(user["id"], None)


async def authenticate_browser(websocket, send_lock, payload):
    action = payload.get("type")
    username = payload.get("username")
    password = payload.get("password")

    try:
        if action == "register":
            user = await asyncio.to_thread(
                chat_store.create_account,
                username,
                password,
            )
        elif action == "login":
            user = await asyncio.to_thread(
                chat_store.authenticate,
                username,
                password,
            )
            if user is None:
                raise ValueError("Username or password is incorrect.")
        else:
            raise ValueError("Sign in or create an account to continue.")
    except (ValueError, sqlite3.Error) as error:
        await send_json(
            websocket,
            send_lock,
            {"type": "error", "text": str(error)},
        )
        return None

    groups = await asyncio.to_thread(chat_store.list_groups, user["id"])
    await send_json(
        websocket,
        send_lock,
        {
            "type": "auth_ok",
            "username": user["username"],
            "groups": groups,
        },
    )
    async with connections_lock:
        connections.setdefault(user["id"], {})[websocket] = send_lock
    return user


async def handle_authenticated_message(websocket, send_lock, user, payload):
    action = payload.get("type")
    user_id = user["id"]

    try:
        if action == "create_group":
            group_id = await asyncio.to_thread(
                chat_store.create_group,
                user_id,
                payload.get("name"),
                payload.get("members", []),
            )
            group = next(
                item
                for item in await asyncio.to_thread(chat_store.list_groups, user_id)
                if item["id"] == group_id
            )
            for member_id in await asyncio.to_thread(
                chat_store.group_member_ids, group_id
            ):
                await send_user(
                    member_id,
                    {
                        "type": "group_added",
                        "group": group,
                        "groups": await asyncio.to_thread(
                            chat_store.list_groups, member_id
                        ),
                    },
                )

        elif action == "history":
            history = await asyncio.to_thread(
                chat_store.get_history,
                user_id,
                payload.get("group_id"),
            )
            await send_json(
                websocket,
                send_lock,
                {
                    "type": "history",
                    "group_id": payload.get("group_id"),
                    "messages": history,
                },
            )

        elif action == "message":
            message = await asyncio.to_thread(
                chat_store.save_text_message,
                user_id,
                payload.get("group_id"),
                payload.get("text"),
            )
            await send_group(
                message["group_id"],
                {"type": "message", "message": message},
            )

        elif action == "voice_note":
            encoded_audio = payload.get("audio")
            if not isinstance(encoded_audio, str):
                raise ValueError("Voice note audio is required.")
            if len(encoded_audio) > 7_000_000:
                raise ValueError("Voice notes must be 5 MB or smaller.")
            try:
                audio = base64.b64decode(encoded_audio, validate=True)
            except (ValueError, binascii.Error) as error:
                raise ValueError("Voice note audio is not valid base64.") from error

            message = await asyncio.to_thread(
                chat_store.save_voice_note,
                user_id,
                payload.get("group_id"),
                audio,
                payload.get("mime_type"),
                payload.get("duration"),
            )
            await send_group(
                message["group_id"],
                {"type": "message", "message": message},
            )

        elif action == "get_voice_note":
            message_id = payload.get("message_id")
            if not isinstance(message_id, str):
                raise ValueError("Voice note ID is required.")
            audio, mime_type = await asyncio.to_thread(
                chat_store.load_voice_note,
                user_id,
                message_id,
            )
            await send_json(
                websocket,
                send_lock,
                {
                    "type": "voice_audio",
                    "message_id": message_id,
                    "mime_type": mime_type,
                    "audio": base64.b64encode(audio).decode("ascii"),
                },
            )

        else:
            raise ValueError("Unknown message type.")

    except (
        ValueError,
        PermissionError,
        OSError,
        sqlite3.Error,
        BotoCoreError,
    ) as error:
        print(f"Chat request failed for {user['username']}: {error}")
        message = (
            "Voice-note storage is unavailable."
            if isinstance(error, BotoCoreError)
            else str(error)
        )
        await send_json(
            websocket,
            send_lock,
            {"type": "error", "text": message},
        )


async def main():
    chat_store.initialize()
    async with serve(
        handle_browser,
        WS_HOST,
        WS_PORT,
        max_size=MAX_MESSAGE_SIZE,
        origins=ALLOWED_ORIGINS,
    ):
        print(f"Group chat WebSocket service listening on {WS_HOST}:{WS_PORT}")
        print(f"Allowed browser origins: {', '.join(ALLOWED_ORIGINS)}")
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nWebSocket service shutting down.")
