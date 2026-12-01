import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

from botocore.exceptions import ClientError


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.getenv("CHAT_DB_PATH", BASE_DIR / "chat.sqlite3"))
VOICE_NOTE_DIR = Path(os.getenv("VOICE_NOTE_DIR", BASE_DIR / "voice_notes"))
VOICE_NOTE_BUCKET = os.getenv("VOICE_NOTE_BUCKET")
MAX_VOICE_NOTE_BYTES = 5 * 1024 * 1024
MAX_VOICE_NOTE_SECONDS = 60
PASSWORD_ITERATIONS = 310_000
ALLOWED_AUDIO_TYPES = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
}


@contextmanager
def _connect():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize():
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS chat_groups (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                owner_id INTEGER NOT NULL REFERENCES users(id),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS group_members (
                group_id TEXT NOT NULL REFERENCES chat_groups(id),
                user_id INTEGER NOT NULL REFERENCES users(id),
                PRIMARY KEY (group_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                group_id TEXT NOT NULL REFERENCES chat_groups(id),
                user_id INTEGER NOT NULL REFERENCES users(id),
                type TEXT NOT NULL CHECK (type IN ('text', 'voice_note')),
                text TEXT,
                storage_key TEXT,
                mime_type TEXT,
                duration REAL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS messages_group_created
                ON messages(group_id, created_at);
            """
        )


def _validate_username(username):
    if not isinstance(username, str):
        raise ValueError("Username must be text.")

    username = username.strip()
    if len(username) > 20 or not re.fullmatch(r"[A-Za-z0-9_.-]{1,20}", username):
        raise ValueError(
            "Username must be 1-20 letters, numbers, dots, underscores, or hyphens."
        )
    return username


def _validate_group_id(group_id):
    if (
        not isinstance(group_id, str)
        or len(group_id) != 32
        or not re.fullmatch(r"[a-f0-9]{32}", group_id)
    ):
        raise ValueError("Group ID is invalid.")
    return group_id


def _validate_message_id(message_id):
    if (
        not isinstance(message_id, str)
        or len(message_id) != 32
        or not re.fullmatch(r"[a-f0-9]{32}", message_id)
    ):
        raise ValueError("Voice note ID is invalid.")
    return message_id


def create_account(username, password):
    username = _validate_username(username)
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise ValueError("Password must contain 8-128 characters.")

    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )

    try:
        with _connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO users (username, password_salt, password_hash)
                VALUES (?, ?, ?)
                """,
                (username, salt, password_hash),
            )
            return {"id": cursor.lastrowid, "username": username}
    except sqlite3.IntegrityError as error:
        raise ValueError("That username is already registered.") from error


def authenticate(username, password):
    try:
        username = _validate_username(username)
    except ValueError:
        return None

    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        return None

    with _connect() as connection:
        user = connection.execute(
            "SELECT id, username, password_salt, password_hash "
            "FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if user is None:
        return None

    submitted_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        user["password_salt"],
        PASSWORD_ITERATIONS,
    )
    if not hmac.compare_digest(submitted_hash, user["password_hash"]):
        return None
    return {"id": user["id"], "username": user["username"]}


def list_groups(user_id):
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT g.id, g.name, g.owner_id, COUNT(m.user_id) AS member_count
            FROM chat_groups AS g
            JOIN group_members AS mine ON mine.group_id = g.id
            JOIN group_members AS m ON m.group_id = g.id
            WHERE mine.user_id = ?
            GROUP BY g.id
            ORDER BY g.name COLLATE NOCASE
            """,
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def create_group(owner_id, name, member_usernames):
    if not isinstance(name, str):
        raise ValueError("Group name must be text.")
    name = name.strip()
    if not 1 <= len(name) <= 60:
        raise ValueError("Group name must contain 1-60 characters.")

    if not isinstance(member_usernames, list) or len(member_usernames) > 49:
        raise ValueError("Add no more than 49 other members at a time.")

    normalized_names = []
    for candidate in member_usernames:
        normalized_names.append(_validate_username(candidate))

    group_id = uuid.uuid4().hex
    with _connect() as connection:
        owner = connection.execute(
            "SELECT username FROM users WHERE id = ?", (owner_id,)
        ).fetchone()
        if owner is None:
            raise PermissionError("Your account is no longer available.")

        members = {owner_id}
        for username in normalized_names:
            user = connection.execute(
                "SELECT id FROM users WHERE username = ?", (username,)
            ).fetchone()
            if user is None:
                raise ValueError(f"No account exists for '{username}'.")
            members.add(user["id"])

        connection.execute(
            "INSERT INTO chat_groups (id, name, owner_id) VALUES (?, ?, ?)",
            (group_id, name, owner_id),
        )
        connection.executemany(
            "INSERT INTO group_members (group_id, user_id) VALUES (?, ?)",
            [(group_id, member_id) for member_id in members],
        )

    return group_id


def group_member_ids(group_id):
    with _connect() as connection:
        rows = connection.execute(
            "SELECT user_id FROM group_members WHERE group_id = ?",
            (group_id,),
        ).fetchall()
    return [row["user_id"] for row in rows]


def _require_membership(connection, user_id, group_id):
    member = connection.execute(
        "SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?",
        (group_id, user_id),
    ).fetchone()
    if member is None:
        raise PermissionError("You are not a member of that group.")


def get_history(user_id, group_id):
    group_id = _validate_group_id(group_id)
    with _connect() as connection:
        _require_membership(connection, user_id, group_id)
        rows = connection.execute(
            """
            SELECT m.id, m.group_id, m.type, m.text, m.mime_type,
                   m.duration, m.created_at, u.username
            FROM messages AS m
            JOIN users AS u ON u.id = m.user_id
            WHERE m.group_id = ?
            ORDER BY m.created_at DESC, m.rowid DESC
            LIMIT 100
            """,
            (group_id,),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def save_text_message(user_id, group_id, text):
    group_id = _validate_group_id(group_id)
    if not isinstance(text, str):
        raise ValueError("Message must be text.")
    text = text.strip()
    if not text or len(text) > 1000:
        raise ValueError("Messages must contain 1-1000 characters.")

    message_id = uuid.uuid4().hex
    with _connect() as connection:
        _require_membership(connection, user_id, group_id)
        user = connection.execute(
            "SELECT username FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if user is None:
            raise PermissionError("Your account is no longer available.")
        connection.execute(
            """
            INSERT INTO messages (id, group_id, user_id, type, text)
            VALUES (?, ?, ?, 'text', ?)
            """,
            (message_id, group_id, user_id, text),
        )

    return {
        "id": message_id,
        "group_id": group_id,
        "type": "text",
        "text": text,
        "username": user["username"],
    }


def _store_audio(message_id, audio, mime_type):
    extension = ALLOWED_AUDIO_TYPES[mime_type]
    storage_key = f"voice-notes/{message_id}.{extension}"

    if VOICE_NOTE_BUCKET:
        import boto3

        boto3.client("s3").put_object(
            Bucket=VOICE_NOTE_BUCKET,
            Key=storage_key,
            Body=audio,
            ContentType=mime_type,
            ServerSideEncryption="AES256",
        )
    else:
        VOICE_NOTE_DIR.mkdir(parents=True, exist_ok=True)
        (VOICE_NOTE_DIR / f"{message_id}.{extension}").write_bytes(audio)

    return storage_key


def save_voice_note(user_id, group_id, audio, mime_type, duration):
    group_id = _validate_group_id(group_id)
    if not isinstance(audio, bytes) or not audio:
        raise ValueError("Voice note audio is required.")
    if len(audio) > MAX_VOICE_NOTE_BYTES:
        raise ValueError("Voice notes must be 5 MB or smaller.")
    if not isinstance(mime_type, str) or mime_type not in ALLOWED_AUDIO_TYPES:
        raise ValueError("This audio format is not supported.")
    if (
        isinstance(duration, bool)
        or not isinstance(duration, (int, float))
        or not 1 <= duration <= MAX_VOICE_NOTE_SECONDS
    ):
        raise ValueError("Voice notes must be 1-60 seconds long.")

    message_id = uuid.uuid4().hex
    with _connect() as connection:
        _require_membership(connection, user_id, group_id)
        user = connection.execute(
            "SELECT username FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if user is None:
            raise PermissionError("Your account is no longer available.")

    storage_key = _store_audio(message_id, audio, mime_type)
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO messages
                (id, group_id, user_id, type, storage_key, mime_type, duration)
            VALUES (?, ?, ?, 'voice_note', ?, ?, ?)
            """,
            (message_id, group_id, user_id, storage_key, mime_type, duration),
        )

    return {
        "id": message_id,
        "group_id": group_id,
        "type": "voice_note",
        "mime_type": mime_type,
        "duration": duration,
        "username": user["username"],
    }


def load_voice_note(user_id, message_id):
    message_id = _validate_message_id(message_id)
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT group_id, storage_key, mime_type
            FROM messages
            WHERE id = ? AND type = 'voice_note'
            """,
            (message_id,),
        ).fetchone()
        if row is None:
            raise ValueError("Voice note was not found.")
        _require_membership(connection, user_id, row["group_id"])

    if VOICE_NOTE_BUCKET:
        import boto3

        try:
            response = boto3.client("s3").get_object(
                Bucket=VOICE_NOTE_BUCKET,
                Key=row["storage_key"],
            )
        except ClientError as error:
            raise OSError("Could not retrieve the voice note from S3.") from error
        audio = response["Body"].read()
    else:
        audio_path = VOICE_NOTE_DIR / Path(row["storage_key"]).name
        try:
            audio = audio_path.read_bytes()
        except OSError as error:
            raise OSError("Could not read the voice note from local storage.") from error

    return audio, row["mime_type"]
