
import os
import socket
import threading
import json

# Server connection details
HOST = os.getenv("TCP_HOST", "127.0.0.1")
PORT = int(os.getenv("TCP_PORT", "5000"))


def send_json(client_socket, payload):
    """Convert a Python dictionary to JSON and send it."""
    message = json.dumps(payload) + "\n"
    client_socket.sendall(message.encode("utf-8"))


def receive_messages(client_socket):
    """Continuously receive messages from the server."""
    buffer = bytearray()

    try:
        while True:
            data = client_socket.recv(4096)

            if not data:
                print("\nDisconnected from the server.")
                break

            buffer.extend(data)

            while b"\n" in buffer:
                raw_line, _, remaining = buffer.partition(b"\n")
                buffer = bytearray(remaining)

                if not raw_line.strip():
                    continue

                try:
                    payload = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    print("\nReceived an invalid message.")
                    continue

                message_type = payload.get("type")

                if message_type == "message":
                    username = payload.get("username", "Unknown")
                    text = payload.get("text", "")
                    print(f"\n{username}: {text}")

                elif message_type == "system":
                    print(f"\n[SYSTEM] {payload.get('text', '')}")

                elif message_type == "error":
                    print(f"\n[ERROR] {payload.get('text', '')}")

                print("> ", end="", flush=True)

    except OSError:
        print("\nConnection to the server was interrupted.")

    finally:
        print("\nMessage receiver stopped.")


def start_client():
    username = input("Enter your username: ").strip()

    if not username or len(username) > 20:
        print("Username must contain between 1 and 20 characters.")
        return

    client_socket = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    )

    receiver_thread = None

    try:
        client_socket.connect((HOST, PORT))

        print("Connected to the TCP Chat Server!")

        send_json(
            client_socket,
            {
                "type": "join",
                "username": username
            }
        )

        receiver_thread = threading.Thread(
            target=receive_messages,
            args=(client_socket,),
            daemon=False
        )

        receiver_thread.start()

        print("\nYou can now send messages.")
        print("Type /quit to leave the chat.")
        print("--------------------------------")

        while True:
            message = input("> ")

            if message.strip().lower() == "/quit":
                print("Leaving the chat...")
                break

            if not message.strip():
                continue

            send_json(
                client_socket,
                {
                    "type": "message",
                    "text": message
                }
            )

    except ConnectionRefusedError:
        print("Connection refused. Is the server running?")

    except OSError as error:
        print(f"Network error: {error}")

    finally:
        try:
            client_socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

        client_socket.close()

        if receiver_thread is not None:
            receiver_thread.join(timeout=3)


if __name__ == "__main__":
    start_client()
