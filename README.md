# TCP-Based Real-Time Chat Application

A multi-user chat application with a Python TCP server, a WebSocket gateway
for browsers, and a lightweight HTML/CSS/JavaScript interface.

## Architecture

- `server.py` runs the newline-delimited JSON TCP chat service.
- `web_client.py` bridges browser WebSocket connections to the TCP service.
- `index.html`, `style.css`, and `script.js` provide the browser interface.
- `client.py` is an optional terminal client.

The TCP service binds to `127.0.0.1` by default, so it is only reachable from
the same machine. The browser gateway listens on all interfaces by default.
Do not expose TCP port `5000` publicly for the browser deployment.

## Run locally

From the project directory, create and activate a virtual environment, then
install dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Run each command below in a separate terminal:

```powershell
py server.py
```

```powershell
py web_client.py
```

```powershell
py -m http.server 8000
```

Open [http://localhost:8000](http://localhost:8000).

## Deploy on an AWS EC2 instance

This basic deployment serves the page over HTTP and exposes the WebSocket
gateway directly. It is suitable for a restricted test, not a production
deployment: the app has no user authentication, transport encryption, or
message persistence.

1. Launch a Linux EC2 instance and install Python 3, Git, and venv support.
2. In the instance's security group, allow inbound TCP ports `22`, `8000`,
   and `8765` from **your IP address only** while testing. Do not add port
   `5000`; the TCP service is local to the instance.
3. SSH into the instance and clone this repository:

   ```bash
   git clone https://github.com/Hamisuemmanuella/Tcp-chat-interface.git
   cd Tcp-chat-interface
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

4. Start each process in a separate SSH session:

   ```bash
   TCP_BIND_HOST=127.0.0.1 TCP_PORT=5000 .venv/bin/python server.py
   ```

   ```bash
   TCP_HOST=127.0.0.1 TCP_PORT=5000 WS_HOST=0.0.0.0 WS_PORT=8765 \
     .venv/bin/python web_client.py
   ```

   ```bash
   .venv/bin/python -m http.server 8000 --bind 0.0.0.0
   ```

5. In your browser, visit `http://<EC2-PUBLIC-IP>:8000`.

The browser automatically selects `ws://` or `wss://` based on the page
protocol. The included gateway is not configured for TLS, so HTTPS/WSS
requires a TLS-terminating reverse proxy and appropriate proxy configuration.
Before allowing public traffic, configure HTTPS/WSS, authentication, and
appropriate network restrictions.

## Configuration

| Variable | Used by | Default | Purpose |
|---|---|---:|---|
| `TCP_BIND_HOST` | `server.py` | `127.0.0.1` | Address the TCP server binds to |
| `TCP_HOST` | `web_client.py`, `client.py` | `127.0.0.1` | TCP server address to connect to |
| `TCP_PORT` | all Python clients/server | `5000` | TCP server port |
| `WS_HOST` | `web_client.py` | `0.0.0.0` | WebSocket gateway bind address |
| `WS_PORT` | `web_client.py` | `8765` | WebSocket gateway port |

The browser client currently connects to port `8765`.

## Dependencies

Install the Python dependency with:

```bash
pip install -r requirements.txt
```
