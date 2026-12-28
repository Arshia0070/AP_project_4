# IMF Datacenter

I built IMF Datacenter for my university Advanced Programming course. A Tkinter desktop client connects to a threaded Python TCP server. The server checks clearance levels, stores account and group information in SQLite, and encrypts file contents on disk.

**Local demo only.** TCP traffic includes plaintext passwords. Keep the default loopback address, use fictional data, and choose a password you do not use elsewhere.

![IMF Datacenter desktop sign-in screen](client.png)

Requires Python 3.12 with Tkinter.

## Quick start

Open a terminal in the repository root. Use Python with Tkinter (on Debian/Ubuntu install python3-tk if needed).

```sh
python -m pip install -r requirements.txt
python server.py
```

Set the secretary password at the first prompt (8–256 characters). Typed characters are hidden. Keep the server running. In another terminal in the same folder run the following command using the same Python environment.

```sh
python client.py
```

Sign in as **secretary** with your chosen password. Launch the client again in another terminal for each simultaneous user. On systems where Python 3 is named python3, use that command throughout.

## Walkthrough

1. Under Agents, create two accounts at levels 1 and 3. IDs are case sensitive. Removing an account invalidates its sessions and deletes groups it owns.
2. In File vault choose New file. Type a title and content or import a UTF-8 text file (up to 250,000 bytes). Select a category and save. Imports copy content to the server and leave the original unchanged.
3. Sign in as an agent. Search by part of a name, or leave the search blank to list accessible files. Double-click to open. Save before navigating away. If another agent saved first, copy your draft before reopening the file. Only agents edit existing files. Only the secretary creates and deletes files.
4. In Messages, choose an ID for direct chat or * for broadcast. Use + Group to create a room. Select #room and use Add member to invite an agent by ID. Refresh to see new groups or agents. New messages arrive by polling every second. English spelling suggestions use an offline word-frequency dictionary and require confirmation. Only lowercase English words are checked.
5. Stop the server with Ctrl+C. Restart in the same directory to reuse the database and vault.

## Design and verification

Run `python -m unittest -v` inside IMF. Tests create temporary directories and launch real servers on ephemeral loopback ports. No running desktop or existing accounts are required.

- client.py contains the Tk interface, socket connection and regex chat parser. The parser converts `Agent1 Agent2 "Are you ready ?"` into sender, receiver and message fields. Requests are newline-delimited UTF-8 JSON. Each TCP connection holds its own session.
- server.py authenticates, checks roles and clearance, stores data and handles chat. A thread handles each client. A shared lock serializes database and vault operations. Revision IDs prevent stale writes.
- models.py defines abstract member and file types, a singleton secretary, role decorators, clearance comparison and authenticated encryption.

| Minimum clearance | File category | Encryption |
| --- | --- | --- |
| 1 | Personnel | AES-256-GCM |
| 2 | Biological | ChaCha20-Poly1305 |
| 3 | Nuclear | AES-256-CCM |

The secretary has level 4. Each level includes all lower levels. Categories and clearance order are project design choices.

## Storage and network limits

The server defaults to 127.0.0.1 on port 5050. Both programs accept --host and --port. The server also accepts --data for a separate storage directory. Use one server process per directory. TCP traffic includes passwords in plaintext. Keep the default loopback binding or use a secure tunnel. Do not expose the port to untrusted networks.

Back up the whole data directory with the server stopped. catalog.db contains salted scrypt password hashes, account information, plaintext file metadata, groups and chat history. vault contains encrypted file bodies. At startup a recursive scan reconnects catalog entries to their encrypted filenames anywhere under vault. Arbitrary external files must be imported through the secretary panel. master.key is stored on the same host. Protect it and the database together. Losing the key makes existing files unreadable. server.log records request outcomes without message bodies or passwords.
