"""Integration tests use a temporary vault and real loopback TCP connections."""

import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from client import Connection, parse_chat
from server import Center, Server, Handler


class NetworkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.start()
        self.admin = self.connect("secretary")
        for level, uid in enumerate(["a", "b", "c"], 1):
            self.admin(
                "add", uid=uid, first="Test", last=uid, password="testing1", level=level
            )
        self.a, self.b, self.c = map(self.connect, "abc")

    def start(self):
        self.server = Server(("127.0.0.1", 0), Handler)
        self.server.center = Center(self.root, "testing1")
        threading.Thread(
            target=self.server.serve_forever, args=(0.02,), daemon=True
        ).start()
        self.addCleanup(self.server.center.db.close)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def connect(self, uid=None):
        conn = Connection(*self.server.server_address)
        self.addCleanup(conn.close)
        if uid:
            conn.call("login", uid=uid, password="testing1")
        return conn.call

    def test_access(self):
        unknown = self.connect()
        with self.assertRaises(ValueError):
            unknown("login", uid="a", password="incorrect")
        with self.assertRaises(ValueError):
            unknown("files")
        for kind in ["Personnel", "Biological", "Nuclear"]:
            self.admin("create", name=kind, kind=kind, text="Confidential — Field report")
            self.assertEqual(self.c("read", name=kind)["text"], "Confidential — Field report")
        self.assertEqual([len(f("files")) for f in (self.a, self.b, self.c)], [1, 2, 3])
        self.assertEqual(len(self.b("files", query="BIO")), 1)
        for action in ("read", "delete"):
            with self.assertRaises(ValueError):
                self.a(action, name="Nuclear")
        with self.assertRaises(ValueError):
            self.a("save", name="Biological", revision="", text="changed")
        self.admin("remove", uid="a")
        self.admin(
            "add", uid="a", first="New", last="Agent", level=3, password="testing1"
        )
        with self.assertRaises(ValueError):
            self.a("files")
        self.c("logout")
        with self.assertRaises(ValueError):
            self.c("agents")

    def test_concurrent_edits_restart_and_tamper(self):
        rev = self.admin("create", name="Plan", kind="Personnel", text="original")

        def edit(call):
            try:
                call("save", name="Plan", text="revised contents", revision=rev)
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(edit, [self.a, self.b])), 1)
        (path,) = self.root.rglob("*.imf")
        self.assertNotIn(b"revised contents", path.read_bytes())
        self.server.shutdown()
        self.server.center.db.close()
        moved = self.root / "vault" / "more" / "nested" / path.name
        moved.parent.mkdir(parents=True)
        path.rename(moved)
        self.start()
        agent = self.connect("a")
        self.assertEqual(agent("read", name="Plan")["text"], "revised contents")
        moved.write_bytes(moved.read_bytes() + b"x")
        with self.assertRaisesRegex(ValueError, "authentication"):
            agent("read", name="Plan")
        self.connect("secretary")("delete", name="Plan")
        self.assertFalse(moved.exists())

    def test_chat(self):
        self.a("send", **parse_chat('a b "Are you ready ?"'))
        self.assertEqual(self.b("inbox")[0][-1], "Are you ready ?")
        self.assertFalse(self.c("inbox"))
        self.a("group", room="field")
        self.a("invite", room="field", uid="b")
        with self.assertRaises(ValueError):
            self.c("send", **parse_chat("c #field hello"))
        with self.assertRaises(ValueError):
            self.c("send", **parse_chat("a b impersonation"))
        self.a("send", **parse_chat("a #field hello"))
        self.b("send", **parse_chat("b * broadcast"))
        self.assertEqual(len(self.b("inbox")), 3)
        self.assertEqual(len(self.c("inbox")), 1)
