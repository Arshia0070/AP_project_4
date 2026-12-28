"""Run one threaded IMF server per data directory."""

import argparse
import getpass
import json
import logging
import os
import re
import socketserver
import sqlite3
import threading
import uuid
from pathlib import Path
from cryptography.exceptions import InvalidTag
from models import Agent, Secretary, TYPES, require, restricted, digest

LIMIT = 2_000_000


def ident(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[\w.-]{1,40}", value),
        "Use 1–40 letters, digits, dots, underscores or hyphens.",
    )
    return value


def clean(value, size=80):
    require(
        isinstance(value, str) and 0 < len(value.strip()) <= len(value) <= size,
        f"Enter 1–{size} characters.",
    )
    return value.strip()


def scan(directory):
    for item in directory.iterdir():
        if item.is_symlink():
            continue
        if item.is_dir():
            yield from scan(item)
        elif item.suffix == ".imf":
            yield item


class Center:
    actions = {
        "agents",
        "add",
        "remove",
        "files",
        "read",
        "create",
        "save",
        "delete",
        "send",
        "inbox",
        "group",
        "groups",
        "invite",
    }

    def __init__(self, root, password=None):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.vault = root / "vault"
        self.vault.mkdir(exist_ok=True)
        key = root / "master.key"
        if not key.exists():
            require(
                not (root / "catalog.db").exists(),
                "Restore the missing master.key first.",
            )
            with key.open("xb") as f:
                f.write(os.urandom(32))
        self.key = key.read_bytes()
        require(len(self.key) == 32, "Invalid key file.")
        self.db = sqlite3.connect(root / "catalog.db", check_same_thread=False)
        self.sql = self.db.execute
        self.db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,first,last,hash BLOB,
          level INTEGER,token TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS files(name TEXT PRIMARY KEY,kind,address,revision);
        CREATE TABLE IF NOT EXISTS rooms(name TEXT PRIMARY KEY,owner REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS members(room REFERENCES rooms(name) ON DELETE CASCADE,
          uid REFERENCES users(id) ON DELETE CASCADE,PRIMARY KEY(room,uid));
        CREATE TABLE IF NOT EXISTS mail(seq INTEGER PRIMARY KEY AUTOINCREMENT,
          recipient REFERENCES users(id) ON DELETE CASCADE,sender,target,body,stamp DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS mailbox ON mail(recipient,seq);
        """)
        if not self.lookup("secretary"):
            password = password or getpass.getpass(
                "Set secretary password (8+ characters): "
            )
            self.insert("secretary", "IMF", "Secretary", password, 4)
            self.db.commit()
        self.secretary = Secretary(self.lookup("secretary"))
        self.paths = {}
        for path in scan(self.vault):
            require(path.name not in self.paths, "Duplicate vault file ID.")
            self.paths[path.name] = path

    def lookup(self, uid):
        return self.sql("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

    def insert(self, uid, first, last, password, level):
        self.sql(
            "INSERT INTO users VALUES(?,?,?,?,?,?)",
            (
                ident(uid),
                clean(first),
                clean(last),
                digest(password),
                level,
                uuid.uuid4().hex,
            ),
        )

    def dispatch(self, session, action, data):
        with self.lock, self.db:
            require(
                isinstance(action, str) and isinstance(data, dict), "Invalid request."
            )
            if action == "login":
                row = self.lookup(ident(data["uid"]))
                user = (
                    self.secretary
                    if row and row[4] == 4
                    else Agent(row) if row else None
                )
                require(user and user.matches(data["password"]), "Invalid credentials.")
                session.user = user
                return dict(
                    uid=user.uid,
                    role=user.role,
                    level=user.level,
                    name=user.name + " " + user.surname,
                )
            user = session.user
            row = user and self.lookup(user.uid)
            require(row and row[5] == user.token, "Please sign in again.")
            if action == "logout":
                session.user = None
                return
            require(action in self.actions, "Unknown operation.")
            return getattr(self, action)(user, **data)

    def agents(self, user):
        fields = "id,first,last,level" if user.role == "secretary" else "id"
        return self.sql(
            f"SELECT {fields} FROM users WHERE level<4 ORDER BY id"
        ).fetchall()

    @restricted("secretary")
    def add(self, user, uid, first, last, password, level):
        require(type(level) is int and level in (1, 2, 3), "Invalid clearance.")
        self.insert(uid, first, last, password, level)

    @restricted("secretary")
    def remove(self, user, uid):
        require(
            self.sql("DELETE FROM users WHERE id=? AND level<4", (uid,)).rowcount,
            "Agent not found.",
        )

    def files(self, user, query=""):
        return [
            (name, kind, TYPES[kind].level)
            for name, kind in self.sql("SELECT name,kind FROM files ORDER BY name")
            if TYPES[kind].level <= user.level and query.casefold() in name.casefold()
        ]

    def locate(self, user, name):
        row = self.sql(
            "SELECT kind,address,revision FROM files WHERE name=?", (name,)
        ).fetchone()
        require(
            row and user.level >= TYPES[row[0]].level,
            "File unavailable at your clearance.",
        )
        kind, address, revision = row
        require(address in self.paths, "Encrypted file missing from storage.")
        return TYPES[kind](name, self.paths[address], revision)

    def read(self, user, name):
        file = self.locate(user, name)
        return dict(text=file.decrypt(self.key), revision=file.revision)

    def write(self, name, kind, text):
        require(
            isinstance(text, str) and len(text.encode()) <= 250000,
            "Maximum 250000 UTF-8 bytes.",
        )
        revision = uuid.uuid4().hex
        path = self.vault / kind / revision[:2] / (revision + ".imf")
        path.parent.mkdir(parents=True, exist_ok=True)
        file = TYPES[kind](name, path, revision)
        path.write_bytes(file.encrypt(self.key, text))
        self.paths[path.name] = path
        self.sql(
            "INSERT OR REPLACE INTO files VALUES(?,?,?,?)",
            (name, kind, path.name, revision),
        )
        return revision

    @restricted("secretary")
    def create(self, user, name, kind, text):
        require(kind in TYPES, "Invalid file category.")
        require(name == clean(name), "Remove outer spaces.")
        require(
            not self.sql("SELECT 1 FROM files WHERE name=?", (name,)).fetchone(),
            "Name taken.",
        )
        return self.write(name, kind, text)

    def discard(self, file):
        # Commit the new catalog before retiring the previous encrypted copy.
        self.db.commit()
        self.paths.pop(file.address.name)
        try:
            file.address.unlink()
        except OSError:
            logging.warning("Could not retire encrypted copy %s", file.address.name)

    @restricted("agent")
    def save(self, user, name, revision, text):
        file = self.locate(user, name)
        require(
            user >= file and file.revision == revision,
            "File changed. Reopen before editing.",
        )
        current = self.write(name, type(file).__name__, text)
        self.discard(file)
        return current

    @restricted("secretary")
    def delete(self, user, name):
        file = self.locate(user, name)
        self.sql("DELETE FROM files WHERE name=?", (name,))
        self.discard(file)

    @restricted("agent")
    def groups(self, user):
        return self.sql(
            "SELECT room,owner FROM members JOIN rooms ON room=name WHERE uid=?",
            (user.uid,),
        ).fetchall()

    @restricted("agent")
    def group(self, user, room):
        self.sql("INSERT INTO rooms VALUES(?,?)", (ident(room), user.uid))
        self.sql("INSERT INTO members VALUES(?,?)", (room, user.uid))

    @restricted("agent")
    def invite(self, user, room, uid):
        require(
            self.sql("SELECT owner FROM rooms WHERE name=?", (room,)).fetchone()
            == (user.uid,),
            "Only the group owner can add members.",
        )
        require(uid != "secretary" and self.lookup(uid), "Unknown agent.")
        self.sql("INSERT INTO members VALUES(?,?)", (room, uid))

    @restricted("agent")
    def send(self, user, sender, receiver, message):
        require(sender == user.uid, "Sender mismatch.")
        body = clean(message, 1500)
        if receiver == "*":
            recipients = {row[0] for row in self.agents(user)}
        elif receiver.startswith("#"):
            recipients = {
                r[0]
                for r in self.sql(
                    "SELECT uid FROM members WHERE room=?", (receiver[1:],)
                )
            }
            require(sender in recipients, "Group unavailable.")
        else:
            require(receiver != "secretary" and self.lookup(receiver), "Unknown agent.")
            recipients = {sender, receiver}
        self.db.executemany(
            "INSERT INTO mail(recipient,sender,target,body) VALUES(?,?,?,?)",
            [(uid, sender, receiver, body) for uid in recipients],
        )

    @restricted("agent")
    def inbox(self, user, after=0):
        return self.sql(
            "SELECT seq,stamp,sender,target,body FROM mail WHERE recipient=? AND seq>? "
            "ORDER BY seq LIMIT 100",
            (user.uid, after),
        ).fetchall()


class Handler(socketserver.StreamRequestHandler):
    user = None

    def handle(self):
        while line := self.rfile.readline(LIMIT + 1):
            action = None
            try:
                require(len(line) <= LIMIT, "Request too large.")
                request = json.loads(line)
                action = request["action"]
                result = self.server.center.dispatch(
                    self, action, request.get("data", {})
                )
                response = {"result": result}
            except InvalidTag:
                response = {"error": "File authentication failed."}
            except sqlite3.IntegrityError:
                response = {"error": "Duplicate ID, group or membership."}
            except ValueError as exc:
                response = {"error": str(exc)}
            except (TypeError, KeyError, AttributeError, sqlite3.ProgrammingError):
                response = {"error": "Invalid request fields."}
            except Exception:
                logging.exception("Operation failed")
                response = {"error": "Server operation failed. Check the server log."}
            logging.info(
                "%s %s %.60r %s",
                self.client_address[0],
                getattr(self.user, "uid", "-"),
                action,
                "error" if "error" in response else "ok",
            )
            self.wfile.write(json.dumps(response, ensure_ascii=False).encode() + b"\n")
            if len(line) > LIMIT:
                return


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5050)
    parser.add_argument(
        "--data", type=Path, default=Path(__file__).resolve().parent / "data"
    )
    args = parser.parse_args()
    os.umask(0o077)
    args.data.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=args.data / "server.log",
        level=logging.INFO,
        format="%(asctime)s %(message)s",
    )
    with Server((args.host, args.port), Handler) as server:
        server.center = Center(args.data)
        print("Listening on", server.server_address, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
