import tempfile
import unittest
from pathlib import Path

import chat_store


class ChatStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        root = Path(self.temporary_directory.name)
        self.original_database_path = chat_store.DATABASE_PATH
        self.original_voice_note_dir = chat_store.VOICE_NOTE_DIR
        self.original_voice_note_bucket = chat_store.VOICE_NOTE_BUCKET
        chat_store.DATABASE_PATH = root / "chat.sqlite3"
        chat_store.VOICE_NOTE_DIR = root / "voice_notes"
        chat_store.VOICE_NOTE_BUCKET = None
        chat_store.initialize()
        self.owner = chat_store.create_account("owner", "correct-horse-1")
        self.member = chat_store.create_account("member", "correct-horse-2")
        self.outsider = chat_store.create_account("outsider", "correct-horse-3")
        self.group_id = chat_store.create_group(
            self.owner["id"],
            "Private group",
            ["member"],
        )

    def tearDown(self):
        chat_store.DATABASE_PATH = self.original_database_path
        chat_store.VOICE_NOTE_DIR = self.original_voice_note_dir
        chat_store.VOICE_NOTE_BUCKET = self.original_voice_note_bucket
        self.temporary_directory.cleanup()

    def test_authentication_and_group_membership_are_enforced(self):
        self.assertEqual(
            chat_store.authenticate("OWNER", "correct-horse-1")["id"],
            self.owner["id"],
        )
        self.assertIsNone(chat_store.authenticate("owner", "wrong-password"))
        self.assertEqual(len(chat_store.list_groups(self.member["id"])), 1)
        self.assertEqual(chat_store.list_groups(self.outsider["id"]), [])

        with self.assertRaises(PermissionError):
            chat_store.get_history(self.outsider["id"], self.group_id)
        with self.assertRaises(PermissionError):
            chat_store.save_text_message(
                self.outsider["id"],
                self.group_id,
                "Not allowed",
            )

    def test_group_text_and_voice_notes_persist_for_members(self):
        text_message = chat_store.save_text_message(
            self.owner["id"],
            self.group_id,
            "Hello group",
        )
        voice_message = chat_store.save_voice_note(
            self.owner["id"],
            self.group_id,
            b"sample audio bytes",
            "audio/webm",
            3,
        )

        history = chat_store.get_history(self.member["id"], self.group_id)
        self.assertEqual([item["id"] for item in history], [
            text_message["id"],
            voice_message["id"],
        ])
        self.assertEqual(history[0]["text"], "Hello group")

        audio, mime_type = chat_store.load_voice_note(
            self.member["id"],
            voice_message["id"],
        )
        self.assertEqual(audio, b"sample audio bytes")
        self.assertEqual(mime_type, "audio/webm")

        with self.assertRaises(PermissionError):
            chat_store.load_voice_note(
                self.outsider["id"],
                voice_message["id"],
            )

    def test_rejects_invalid_voice_note_size_and_duration(self):
        with self.assertRaises(ValueError):
            chat_store.save_voice_note(
                self.owner["id"],
                self.group_id,
                b"x" * (chat_store.MAX_VOICE_NOTE_BYTES + 1),
                "audio/webm",
                3,
            )
        with self.assertRaises(ValueError):
            chat_store.save_voice_note(
                self.owner["id"],
                self.group_id,
                b"audio",
                "audio/webm",
                61,
            )


if __name__ == "__main__":
    unittest.main()
