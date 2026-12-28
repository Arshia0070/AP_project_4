"""IMF desktop client. All shared state is accessed over the socket."""

import argparse
import json
import re
import socket
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from pathlib import Path


class Connection:
    def __init__(self, host, port):
        self.socket = socket.create_connection((host, port), timeout=6)
        self.stream = self.socket.makefile("rb")

    def call(self, action, **data):
        packet = json.dumps(dict(action=action, data=data), ensure_ascii=False)
        self.socket.sendall(packet.encode() + b"\n")
        line = self.stream.readline()
        if not line:
            raise ConnectionError("Server disconnected.")
        response = json.loads(line)
        if "error" in response:
            raise ValueError(response["error"])
        return response["result"]

    def close(self):
        self.stream.close()
        self.socket.close()


def parse_chat(line):
    match = re.fullmatch(r"([\w.-]+)\s+(\*|#?[\w.-]+)\s+(.+)", line.strip())
    if not match:
        raise ValueError("Expected sender, recipient and message.")
    sender, receiver, message = match.groups()
    if message.startswith('"') and message.endswith('"'):
        message = json.loads(message)
    return dict(sender=sender, receiver=receiver, message=message)


NAVY, INK, PAPER, TEAL = "#11273a", "#163349", "#f2f6f7", "#08776e"
FONT = "DejaVu Sans"


def frame(parent, side="top", expand=False, **options):
    panel = tk.Frame(parent, bg=parent["bg"])
    panel.pack(side=side, fill="both" if expand else "x", expand=expand, **options)
    return panel


def label(parent, text, size=10, color=INK, bold=False, **options):
    tk.Label(
        parent,
        text=text,
        bg=parent["bg"],
        fg=color,
        anchor="w",
        font=(FONT, size, "bold" if bold else "normal"),
    ).pack(fill="x", **options)


def button(parent, text, command, color=TEAL, **options):
    b = tk.Button(
        parent,
        text=text,
        bg=color,
        fg="white",
        activebackground="#225365",
        activeforeground="white",
        font=(FONT, 10, "bold"),
        command=command,
        relief="flat",
        bd=0,
        padx=14,
        pady=9,
        cursor="hand2",
    )
    b.pack(**options)
    return b


def entry(parent, hint="", secret=False, **options):
    if hint:
        label(parent, hint, pady=(9, 3))
    box = tk.Entry(
        parent,
        font=(FONT, 11),
        relief="flat",
        highlightthickness=1,
        highlightbackground="#cbd7dc",
        highlightcolor=TEAL,
        show="•" if secret else "",
        fg=INK,
    )
    box.pack(fill="x", ipady=7, **options)
    return box


def editor(parent):
    box = tk.Text(
        parent,
        font=(FONT, 11),
        wrap="word",
        fg=INK,
        padx=15,
        pady=12,
        width=30,
        height=6,
        relief="flat",
        undo=True,
    )
    box.pack(fill="both", expand=True, pady=10)
    return box


class App:
    def __init__(self, root, host, port):
        self.root, self.host, self.port = root, host, port
        root.title("IMF   /   Datacenter")
        root.geometry("1040x690")
        root.minsize(910, 600)
        root.config(bg=PAPER)
        root.report_callback_exception = self.error
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Treeview",
            rowheight=36,
            font=(FONT, 10),
            foreground=INK,
            background="white",
            borderwidth=0,
        )
        style.map("Treeview", background=[("selected", TEAL)])
        style.configure(
            "Treeview.Heading",
            background="#dce7eb",
            foreground=INK,
            font=(FONT, 9, "bold"),
            padding=8,
        )
        self.conn = None
        self.login()

    def error(self, kind, exc, trace):
        if isinstance(exc, OSError) and self.conn:
            self.login()
        messagebox.showerror("IMF", str(exc), parent=self.root)

    def clear(self, parent):
        for widget in parent.winfo_children():
            widget.destroy()

    def login(self):
        if self.conn:
            self.conn.close()
            self.conn = None
        self.clear(self.root)
        left = frame(self.root, "left")
        left.config(bg=NAVY, width=410)
        left.pack_configure(fill="y")
        left.pack_propagate(False)
        label(left, "I M F    /    04", 13, "#69e1c4", True, padx=45, pady=50)
        globe = tk.Canvas(left, width=300, height=220, bg=NAVY, highlightthickness=0)
        globe.pack(pady=12)
        for radius in (105, 78, 42, 1):
            globe.create_oval(
                150 - radius, 5, 150 + radius, 215, outline="#488582", width=2
            )
            globe.create_oval(
                45, 110 - radius, 255, 110 + radius, outline="#488582", width=2
            )
        globe.create_line(16, 160, 284, 60, fill="#69e1c4", width=2)
        globe.create_oval(216, 79, 230, 93, fill="#69e1c4", outline="")
        label(
            left, "Mission files\n& intelligence", 26, "white", True, padx=45, pady=20
        )
        card = tk.Frame(self.root, bg=PAPER)
        card.place(relx=0.71, rely=0.49, anchor="center", width=350)
        label(card, "Datacenter", 25, INK, True)
        label(card, f"{self.host}   /   {self.port}", 10, TEAL, pady=(4, 22))
        uid = entry(card, "Account ID")
        pwd = entry(card, "Password", True)

        def connect():
            conn = Connection(self.host, self.port)
            try:
                self.user = conn.call("login", uid=uid.get(), password=pwd.get())
            except Exception:
                conn.close()
                raise
            self.conn, self.call = conn, conn.call
            self.home()

        pwd.bind("<Return>", lambda e: connect())
        button(card, "Sign in   →", connect, fill="x", pady=24)
        uid.focus_set()

    def home(self):
        self.clear(self.root)
        self.admin = self.user["role"] == "secretary"
        rail = frame(self.root, "left")
        rail.config(bg=NAVY, width=216)
        rail.pack_configure(fill="y")
        rail.pack_propagate(False)
        label(rail, "I M F    /    04", 14, "#69e1c4", True, padx=20, pady=30)
        for title, action in [
            ("File vault", self.files),
            ("Agents", self.agents) if self.admin else ("Messages", self.chat),
        ]:
            button(rail, title, action, "#203e54", fill="x", padx=14, pady=4)
        button(rail, "Sign out", self.login, NAVY, side="bottom", pady=16)
        label(
            rail,
            self.user["role"].upper() + "   /   L" + str(self.user["level"]),
            9,
            "#69e1c4",
            True,
            side="bottom",
            padx=20,
        )
        label(rail, self.user["uid"], 12, "white", True, side="bottom", padx=20, pady=6)
        self.main = frame(self.root, expand=True, padx=26, pady=22)
        self.files()

    def page(self, title):
        self.clear(self.main)
        label(self.main, title, 22, INK, True, pady=(0, 14))

    def table(self, headers):
        grid = ttk.Treeview(
            self.main, columns=headers, show="headings", selectmode="browse"
        )
        for h in headers:
            grid.heading(h, text=h)
            grid.column(h, width=110, anchor="center")
        grid.pack(fill="both", expand=True, pady=12)

        def selected():
            if not grid.focus():
                raise ValueError("Select a row first.")
            return grid.item(grid.focus(), "text")

        return grid, selected

    def files(self):
        self.page("File vault")
        bar = frame(self.main)
        search = entry(bar, side="left", expand=True)
        grid, selected = self.table(("File name", "Category", "Clearance"))

        def refresh():
            rows = self.call("files", query=search.get())
            grid.delete(*grid.get_children())
            for row in rows:
                grid.insert("", "end", text=row[0], values=row)

        def delete():
            name = selected()
            if messagebox.askyesno("Delete file", f"Delete {name}?"):
                self.call("delete", name=name)
                refresh()

        button(bar, "Search", refresh, side="left", padx=(8, 0))
        search.bind("<Return>", lambda e: refresh())
        grid.bind("<Double-1>", lambda e: self.document(selected()))
        controls = frame(self.main)
        button(controls, "Open file", lambda: self.document(selected()), side="left")
        if self.admin:
            button(controls, "+ New file", self.document, INK, side="left", padx=8)
            button(controls, "Delete", delete, "#993940", side="right")
        refresh()

    def document(self, name=None):
        record = self.call("read", name=name) if name else None
        self.page(name or "New file")
        if not name:
            title = entry(self.main, "File name")
            kind = ttk.Combobox(
                self.main,
                values=["Personnel", "Biological", "Nuclear"],
                state="readonly",
            )
            kind.current(0)
            kind.pack(fill="x", pady=8)
        box = editor(self.main)
        if record:
            box.insert("1.0", record["text"])
            if self.admin:
                box.config(state="disabled")

        def load():
            path = filedialog.askopenfilename()
            if path:
                content = Path(path).read_text(encoding="utf-8")
                box.delete("1.0", "end")
                box.insert("1.0", content)
                if not title.get():
                    title.insert(0, Path(path).name)

        def save():
            text = box.get("1.0", "end-1c")
            if name:
                self.call("save", name=name, revision=record["revision"], text=text)
            else:
                self.call("create", name=title.get(), kind=kind.get(), text=text)
            self.files()

        bar = frame(self.main)
        button(bar, "Back", self.files, INK, side="left")
        if not name:
            button(bar, "Import UTF-8 file", load, INK, side="left", padx=8)
        if not name or not self.admin:
            button(bar, "Save file", save, side="right")

    def agents(self):
        self.page("Agents")
        grid, selected = self.table(("ID", "First name", "Last name", "Level"))
        for row in self.call("agents"):
            grid.insert("", "end", text=row[0], values=row)

        def remove():
            uid = selected()
            if messagebox.askyesno("Remove agent", f"Remove {uid} and their groups?"):
                self.call("remove", uid=uid)
                self.agents()

        bar = frame(self.main)
        button(bar, "+ Add agent", self.add, side="left")
        button(bar, "Remove", remove, "#993940", side="right")
        button(bar, "Refresh", self.agents, INK, side="right", padx=8)

    def add(self):
        self.page("New agent")
        boxes = {
            key: entry(self.main, hint, key == "password")
            for key, hint in [
                ("uid", "ID"),
                ("first", "First name"),
                ("last", "Last name"),
                ("password", "Password (8+ characters)"),
            ]
        }
        label(self.main, "Clearance", pady=8)
        level = ttk.Combobox(self.main, values=[1, 2, 3], state="readonly")
        level.current(0)
        level.pack(fill="x")

        def submit():
            self.call(
                "add", level=int(level.get()), **{k: b.get() for k, b in boxes.items()}
            )
            self.agents()

        button(self.main, "Create agent", submit, side="right", pady=20)
        button(self.main, "Back", self.agents, INK, side="left", pady=20)

    def chat(self):
        self.page("Messages")
        bar = frame(self.main)
        targets = (
            ["*"]
            + [a[0] for a in self.call("agents")]
            + ["#" + g[0] for g in self.call("groups")]
        )
        target = ttk.Combobox(bar, values=targets, width=20, state="readonly")
        target.pack(side="left")

        def group():
            room = simpledialog.askstring("New group", "Group ID")
            if room:
                self.call("group", room=room)
                self.chat()

        def invite():
            if not target.get().startswith("#"):
                raise ValueError("Select a group you own first.")
            uid = simpledialog.askstring("Add member", "Agent ID")
            if uid:
                self.call("invite", room=target.get()[1:], uid=uid)
                messagebox.showinfo("Group", "Member added.")

        button(bar, "+ Group", group, INK, side="left", padx=6)
        button(bar, "Add member", invite, INK, side="left")
        button(bar, "Refresh", self.chat, INK, side="right")
        label(
            self.main,
            "Choose an agent, #group or * for all agents. Times are UTC.",
            pady=(10, 0),
        )
        history = editor(self.main)
        history.config(state="disabled")
        compose = frame(self.main)
        body = entry(compose, side="left", expand=True)
        last = 0

        def poll():
            nonlocal last
            if not history.winfo_exists():
                return
            rows = self.call("inbox", after=last)
            if rows:
                history.config(state="normal")
                for last, stamp, sender, receiver, message in rows:
                    history.insert("end", f"{stamp}    {sender} → {receiver}\n", "meta")
                    history.insert("end", message + "\n\n")
                history.tag_config("meta", foreground=TEAL, font=(FONT, 9, "bold"))
                history.config(state="disabled")
                history.see("end")
            self.root.after(1000, poll)

        def send():
            if not target.get():
                raise ValueError("Choose a recipient first.")
            packet = parse_chat(
                f"{self.user['uid']} {target.get()} " + json.dumps(body.get())
            )
            self.call("send", **packet)
            body.delete(0, "end")

        def correct():
            from spellchecker import SpellChecker

            if not hasattr(self, "spell"):
                self.spell = SpellChecker(distance=1)

            def suggest(match):
                word = match.group()
                return self.spell.correction(word) or word

            suggestion = re.sub(r"\b[a-z]{3,24}\b", suggest, body.get())
            if suggestion == body.get():
                messagebox.showinfo("English spelling", "No suggestions.")
            elif messagebox.askyesno("Use this correction?", suggestion):
                body.delete(0, "end")
                body.insert(0, suggestion)

        button(compose, "Spelling", correct, INK, side="right", padx=(8, 0))
        button(compose, "Send", send, side="right", padx=(8, 0))
        body.bind("<Return>", lambda e: send())
        poll()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5050)
    args = parser.parse_args()
    root = tk.Tk()
    App(root, args.host, args.port)
    root.mainloop()
