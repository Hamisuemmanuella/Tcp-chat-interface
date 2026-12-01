
import os
import socket
import threading
import json

# Keep the TCP service private to this machine by default.
HOST = os.getenv("TCP_BIND_HOST", "127.0.0.1")
PORT = int(os.getenv("TCP_PORT", "5000"))

# Stores connected users
clients = {}

# Protects shared client information
clients_lock = threading.Lock()


def send_json(client_socket, payload, send_lock):
    """Send a JSON message to a client."""
    message = json.dumps(payload) + "\n"

    with send_lock:
        client_socket.sendall(message.encode("utf-8"))


def broadcast(payload):
    """Send a message to all connected clients."""

    with clients_lock:
        recipients = list(clients.items())

    for client_socket, client_info in recipients:
        try:
            send_json(
                client_socket,
                payload,
                client_info["send_lock"]
            )
        except OSError:
            with clients_lock:
                clients.pop(client_socket, None)

            try:
                client_socket.close()
            except OSError:
                pass


def handle_client(client_socket, address):
    """Handle communication with one connected user."""

    username = None
    send_lock = threading.Lock()
    buffer = bytearray()

    print(f"New connection: {address}")

    try:
        while True:

            data = client_socket.recv(4096)

            if not data:
                break

            buffer.extend(data)

            # TCP is a byte stream, so identify complete
            # application messages using newline delimiters.
            while b"\n" in buffer:

                raw_line, _, remaining = buffer.partition(b"\n")
                buffer = bytearray(remaining)

                if not raw_line.strip():
                    continue

                try:
                    payload = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    send_json(
                        client_socket,
                        {"type": "error", "text": "Invalid JSON."},
                        send_lock
                    )
                    continue

                if not isinstance(payload, dict):
                    send_json(
                        client_socket,
                        {"type": "error", "text": "Invalid message format."},
                        send_lock
                    )
                    continue

                # Register a username when a client first joins
                if username is None:

                    if payload.get("type") != "join":
                        send_json(
                            client_socket,
                            {"type": "error", "text": "Send your username first."},
                            send_lock
                        )
                        continue

                    candidate = payload.get("username", "")

                    if not isinstance(candidate, str):
                        candidate = ""

                    candidate = candidate.strip()

                    if not candidate or len(candidate) > 20:
                        send_json(
                            client_socket,
                            {"type": "error", "text": "Username must be 1-20 characters."},
                            send_lock
                        )
                        continue

                    with clients_lock:

                        existing_names = [
                            info["username"].casefold()
                            for info in clients.values()
                        ]

                        if candidate.casefold() in existing_names:
                            duplicate = True
                        else:
                            duplicate = False
                            username = candidate

                            clients[client_socket] = {
                                "username": username,
                                "send_lock": send_lock
                            }

                    if duplicate:
                        send_json(
                            client_socket,
                            {"type": "error", "text": "Username already taken."},
                            send_lock
                        )
                        continue

                    send_json(
                        client_socket,
                        {
                            "type": "system",
                            "text": f"Welcome, {username}!"
                        },
                        send_lock
                    )

                    print(f"{username} joined the chat.")

                    broadcast({
                        "type": "system",
                        "text": f"{username} joined the chat."
                    })

                # Process normal chat messages
                elif payload.get("type") == "message":

                    message_text = payload.get("text", "")

                    if not isinstance(message_text, str):
                        continue

                    message_text = message_text.strip()

                    if not message_text:
                        continue

                    if len(message_text) > 1000:
                        send_json(
                            client_socket,
                            {"type": "error", "text": "Message is too long."},
                            send_lock
                        )
                        continue

                    broadcast({
                        "type": "message",
                        "username": username,
                        "text": message_text
                    })

                else:
                    send_json(
                        client_socket,
                        {"type": "error", "text": "Unknown message type."},
                        send_lock
                    )

    except OSError as error:
        print(f"Connection error: {error}")

    finally:

        if username is not None:

            with clients_lock:
                clients.pop(client_socket, None)

            print(f"{username} disconnected.")

            broadcast({
                "type": "system",
                "text": f"{username} has left the chat."
            })

        client_socket.close()


def start_server():
    """Create and start the TCP chat server."""

    server_socket = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    )

    server_socket.setsockopt(
        socket.SOL_SOCKET,
        socket.SO_REUSEADDR,
        1
    )

    server_socket.bind((HOST, PORT))
    server_socket.listen(10)

    print(f"TCP Chat Server running on {HOST}:{PORT}")
    print("Waiting for client connections...")
    print("Press CTRL+C to stop the server.")

    try:
        while True:

            client_socket, address = server_socket.accept()

            client_thread = threading.Thread(
                target=handle_client,
                args=(client_socket, address),
                daemon=True
            )

            client_thread.start()

    except KeyboardInterrupt:
        print("\nShutting down server...")

    finally:
        server_socket.close()


if __name__ == "__main__":
    start_server()
