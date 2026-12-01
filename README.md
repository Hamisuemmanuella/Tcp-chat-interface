# Connect Chat

Connect is a browser-based group chat prototype with account sign-in,
member-only groups, text messages, and voice notes. The browser connects to a
Python WebSocket service. SQLite stores accounts, group membership, and
message metadata; audio is stored locally for development or in a private S3
bucket when configured.

The original `server.py` and `client.py` remain a separate TCP broadcast demo.
They do not share accounts, groups, or message history with the browser app.
Do not expose TCP port `5000`.

## Run locally

From the project directory, create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Run the WebSocket service and static website in separate terminals:

```powershell
py web_client.py
```

```powershell
py -m http.server 8000 --bind 127.0.0.1
```

Open [http://localhost:8000](http://localhost:8000). Localhost is a secure
browser context for microphone recording. Create accounts for each test user,
create a group, and enter the other users' exact usernames separated by commas.

Voice notes are limited to 60 seconds and 5 MB. Without an S3 bucket configured,
audio files are stored in the local `voice_notes/` directory.

## AWS deployment requirements

Do not deploy the account and voice-note app over plain public HTTP. Passwords
and audio must travel over HTTPS/WSS, and browsers require a secure context for
microphone recording. Use a domain name with a TLS certificate and a reverse
proxy such as Nginx:

- Nginx serves the static files over HTTPS on port `443`.
- Nginx proxies the `/ws` WebSocket path to `127.0.0.1:8765`.
- The Python WebSocket process binds to loopback; do not expose `8765`.
- Keep the SQLite database on the instance's persistent disk and back it up.
- Keep S3 Block Public Access enabled. The app accesses voice-note objects
  through the EC2 instance role, not public object URLs or embedded AWS keys.

After DNS points your domain to the instance and a TLS certificate is installed,
an Nginx site can serve the frontend and proxy WebSockets like this:

```nginx
server {
    listen 80;
    server_name chat.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name chat.example.com;

    ssl_certificate /etc/letsencrypt/live/chat.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/chat.example.com/privkey.pem;

    location = / {
        alias /home/ubuntu/Tcp-chat-interface/index.html;
    }

    location = /index.html {
        alias /home/ubuntu/Tcp-chat-interface/index.html;
    }

    location = /style.css {
        alias /home/ubuntu/Tcp-chat-interface/style.css;
    }

    location = /script.js {
        alias /home/ubuntu/Tcp-chat-interface/script.js;
    }

    location /ws {
        proxy_pass http://127.0.0.1:8765;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 3600s;
    }

    location / {
        return 404;
    }
}
```

Configure these environment variables for the WebSocket service:

| Variable | Default | Purpose |
|---|---|---|
| `WS_HOST` | `127.0.0.1` | WebSocket bind address |
| `WS_PORT` | `8765` | WebSocket listen port |
| `ALLOWED_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Comma-separated browser origins permitted to connect |
| `CHAT_DB_PATH` | `chat.sqlite3` beside the app | SQLite database path |
| `VOICE_NOTE_DIR` | `voice_notes/` beside the app | Local audio storage when S3 is not configured |
| `VOICE_NOTE_BUCKET` | unset | Private S3 bucket name; enables S3 audio storage |

Set `ALLOWED_ORIGINS` to the exact HTTPS site origin, for example
`https://chat.example.com`. Do not include a path or trailing slash.
When the page is HTTPS, the browser connects to the same host's `/ws` path.

### EC2 security group

For a public HTTPS site, allow:

- SSH TCP `22` from your IP only.
- HTTP TCP `80` and HTTPS TCP `443` from the intended audience.

Do not add inbound rules for TCP `5000`, `8000`, or `8765`. Nginx should be the
only public web entry point; the app services listen locally on the instance.

### S3 permissions for voice notes

Create a private S3 bucket with Block Public Access enabled, then attach an
EC2 IAM role with only object read/write access to the app's voice-note prefix.
Replace `YOUR_BUCKET_NAME` with the bucket name:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject"],
      "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME/voice-notes/*"
    }
  ]
}
```

Attach the role to the EC2 instance, then set `VOICE_NOTE_BUCKET` to that
bucket's name. Do not put AWS access keys in the repository or environment
files. Boto3 uses the instance role automatically.

## Security and current scope

- Passwords are stored as salted PBKDF2 hashes; group history and voice-note
  downloads are checked against group membership.
- This is a prototype. It does not yet include email verification, password
  reset, rate limiting, moderation, or account recovery.
- Group members are selected by existing username when a group is created.
- Voice notes are not automatically deleted; avoid sensitive recordings until
  deletion and retention controls are added.
- Live voice/video calls are not implemented.
- SQLite is suitable for a single-instance prototype, not a horizontally
  scaled multi-instance service.

## Tests

Run the focused storage and membership tests with:

```powershell
python -m unittest discover -s tests -v
```
