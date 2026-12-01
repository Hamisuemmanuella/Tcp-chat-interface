
import asyncio
import json
import os

from websockets.asyncio.server import serve

# Existing TCP server configuration
TCP_HOST = os.getenv("TCP_HOST", "127.0.0.1")
TCP_PORT = int(os.getenv("TCP_PORT", "5000"))

# Browser WebSocket gateway configuration
WS_HOST = os.getenv("WS_HOST", "0.0.0.0")
WS_PORT = int(os.getenv("WS_PORT", "8765"))


async def handle_browser(websocket):
    """Bridge one browser connection to the TCP chat server."""

    try:
        reader, writer = await asyncio.open_connection(
            TCP_HOST,
            TCP_PORT
        )

    except OSError:
        await websocket.send(json.dumps({
            "type": "error",
            "text": "Cannot connect to the TCP chat server."
        }))
        return

    print("Browser connected to the WebSocket gateway.")

    async def browser_to_tcp():
        """Forward browser messages to the TCP server."""

        async for raw_message in websocket:

            if not isinstance(raw_message, str):
                await websocket.send(json.dumps({
                    "type": "error",
                    "text": "Only text messages are supported."
                }))
                continue

            try:
                payload = json.loads(raw_message)

            except json.JSONDecodeError:
                await websocket.send(json.dumps({
                    "type": "error",
                    "text": "Invalid JSON message."
                }))
                continue

            if not isinstance(payload, dict):
                await websocket.send(json.dumps({
                    "type": "error",
                    "text": "Invalid message format."
                }))
                continue

            # Send newline-delimited JSON to the TCP server
            message = json.dumps(payload) + "\n"

            writer.write(message.encode("utf-8"))
            await writer.drain()

    async def tcp_to_browser():
        """Forward TCP server responses to the browser."""

        while True:
            line = await reader.readline()

            if not line:
                break

            try:
                payload = json.loads(line.decode("utf-8"))

            except (UnicodeDecodeError, json.JSONDecodeError):
                print("Received invalid JSON from TCP server.")
                continue

            await websocket.send(json.dumps(payload))

    tasks = []

    try:
        tasks = [
            asyncio.create_task(browser_to_tcp()),
            asyncio.create_task(tcp_to_browser())
        ]

        # Continue until either side disconnects
        done, pending = await asyncio.wait(
            tasks,
            return_when=asyncio.FIRST_COMPLETED
        )

        for task in done:
            error = task.exception()

            if error:
                print(f"Gateway connection error: {error}")

        for task in pending:
            task.cancel()

        await asyncio.gather(
            *pending,
            return_exceptions=True
        )

    finally:
        for task in tasks:
            if not task.done():
                task.cancel()

        await asyncio.gather(
            *tasks,
            return_exceptions=True
        )

        writer.close()

        try:
            await writer.wait_closed()
        except OSError:
            pass

        print("Browser connection closed.")


async def main():
    """Start the WebSocket gateway."""

    async with serve(
        handle_browser,
        WS_HOST,
        WS_PORT
    ):
        print("WebSocket gateway is running.")
        print(f"Listening on ws://{WS_HOST}:{WS_PORT}")
        print("Waiting for browser connections...")

        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        print("\nWebSocket gateway shutting down.")
