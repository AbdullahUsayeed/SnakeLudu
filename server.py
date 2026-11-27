#!/usr/bin/env python3
"""Snake Ludo - a tiny authoritative game server.

Python 3.8+, standard library only. The server owns the dice and the board, so
two phones can never drift apart. It also serves the game page.

Run:
    python3 server.py
    # open http://localhost:8000 on two devices (or two browser tabs)

Environment:
    HOST   interface to bind   (default 0.0.0.0)
    PORT   TCP port            (default 8000)
"""
from __future__ import annotations

import json
import os
import random
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8000"))
ROOT = os.path.dirname(os.path.abspath(__file__))

SNAKES = {16: 6, 47: 26, 49: 11, 56: 53, 62: 19, 64: 60, 87: 24, 93: 73, 95: 75, 98: 78}
LADDERS = {1: 38, 4: 14, 9: 31, 21: 42, 28: 84, 36: 44, 51: 67, 71: 91, 80: 100}
ONLINE_WINDOW = 15      # seconds before a player is shown as offline
IDLE_TAKEOVER = 120     # seconds before an idle seat can be replaced
MAIN = "MAIN"

ROOMS = {}
LOCK = threading.RLock()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".webp": "image/webp",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


def now():
    return time.time()


def cleanup():
    stale = [code for code, room in ROOMS.items() if now() - room["updated"] > 12 * 3600]
    for code in stale:
        ROOMS.pop(code, None)


def clean_name(name, fallback):
    name = " ".join(str(name or "").split())[:20]
    return name or fallback


def seat_of(room, token):
    if not token:
        return -1
    token = str(token)
    for i, player in enumerate(room["players"]):
        if player and secrets.compare_digest(player["token"], token):
            return i
    return -1


def new_room(name):
    cleanup()
    token = secrets.token_urlsafe(24)
    room = {
        "code": MAIN,
        "created": now(),
        "updated": now(),
        "version": 1,
        "pos": [0, 0],
        "turn": 0,
        "winner": None,
        "last_roll": None,
        "move": None,
        "log": ["New game. Player 1 starts."],
        "players": [
            {"name": clean_name(name, "Player 1"), "token": token, "last_seen": now()},
            None,
        ],
    }
    ROOMS[MAIN] = room
    return room, token, 0


def fresh_board(room, note):
    room["pos"] = [0, 0]
    room["turn"] = 0
    room["winner"] = None
    room["last_roll"] = None
    room["move"] = None
    room["log"] = [note]


def public(room, token=None):
    me = seat_of(room, token)
    if me >= 0:
        room["players"][me]["last_seen"] = now()
    players = []
    for player in room["players"]:
        if not player:
            players.append(None)
        else:
            players.append({
                "name": player["name"],
                "connected": now() - player["last_seen"] < ONLINE_WINDOW,
            })
    return {
        "room": room["code"],
        "players": players,
        "both": all(p is not None for p in room["players"]),
        "you": me,
        "pos": list(room["pos"]),
        "turn": room["turn"],
        "winner": room["winner"],
        "last_roll": room["last_roll"],
        "move": room["move"],
        "log": room["log"][-8:],
        "version": room["version"],
        "server_time": int(now()),
    }


def add_log(room, text):
    room["log"].append(text)
    room["log"] = room["log"][-30:]


def join(token, name):
    """One shared room: first player waits, second player starts the board."""
    cleanup()
    room = ROOMS.get(MAIN)
    if not room:
        return new_room(name) + (None,)

    me = seat_of(room, token)
    if me >= 0:
        if name:
            room["players"][me]["name"] = clean_name(name, room["players"][me]["name"])
        room["players"][me]["last_seen"] = now()
        room["updated"] = now()
        room["version"] += 1
        add_log(room, f"{room['players'][me]['name']} reconnected.")
        return room, room["players"][me]["token"], me, None

    for i in (0, 1):
        if room["players"][i] is None:
            tok = secrets.token_urlsafe(24)
            room["players"][i] = {
                "name": clean_name(name, f"Player {i + 1}"),
                "token": tok,
                "last_seen": now(),
            }
            fresh_board(room, "New game. Player 1 starts.")
            room["version"] += 1
            room["updated"] = now()
            add_log(room, f"Player {i + 1} joined.")
            return room, tok, i, None

    # Both seats filled: free one if the device has been gone for a while.
    for i, player in enumerate(room["players"]):
        if player and now() - player["last_seen"] > IDLE_TAKEOVER:
            tok = secrets.token_urlsafe(24)
            room["players"][i] = {
                "name": clean_name(name, f"Player {i + 1}"),
                "token": tok,
                "last_seen": now(),
            }
            fresh_board(room, "An idle phone was replaced. New game. Player 1 starts.")
            room["version"] += 1
            room["updated"] = now()
            add_log(room, f"Player {i + 1} joined.")
            return room, tok, i, None

    return None, None, None, ("Both seats are taken. If the other phone is closed, "
                              "wait two minutes and tap Try again.")


def leave(room, me):
    name = room["players"][me]["name"]
    room["players"][me] = None
    room["version"] += 1
    room["updated"] = now()
    add_log(room, f"{name} left. Waiting for a player.")
    if all(player is None for player in room["players"]):
        ROOMS.pop(room["code"], None)


def roll(room, me):
    if room["winner"] is not None:
        return "The game is over. Start a new game."
    if not all(room["players"]):
        return "Waiting for the second player."
    if me != room["turn"]:
        return "It is not your turn."

    name = room["players"][me]["name"]
    d = random.randint(1, 6)
    old = room["pos"][me]
    target = old + d
    move = {"player": me, "roll": d, "from": old, "path": [], "to": old,
            "jump": None, "kind": None}

    if target > 100:
        move["kind"] = "overshoot"
        add_log(room, f"{name} rolled {d} and needs an exact roll for 100.")
    else:
        path = list(range(old + 1, target + 1))
        jump = LADDERS.get(target)
        kind = "ladder" if jump else None
        if jump is None:
            jump = SNAKES.get(target)
            kind = "snake" if jump else None
        final = jump if jump is not None else target
        room["pos"][me] = final
        move.update({"path": path, "to": final, "jump": jump, "kind": kind})
        if kind == "ladder":
            add_log(room, f"{name} rolled {d}. Ladder {target} → {final}!")
        elif kind == "snake":
            add_log(room, f"{name} rolled {d}. Snake {target} → {final}!")
        else:
            add_log(room, f"{name} rolled {d} and moved to {final}.")
        if final == 100:
            room["winner"] = me
            add_log(room, f"{name} wins!")

    if room["winner"] is None:
        if d == 6 and move["kind"] != "overshoot":
            add_log(room, f"{name} rolled a 6 and goes again.")
        else:
            room["turn"] = 1 - room["turn"]

    room["last_roll"] = d
    room["move"] = move
    room["version"] += 1
    room["updated"] = now()
    return None


def reset(room):
    room["pos"] = [0, 0]
    room["turn"] = 0
    room["winner"] = None
    room["last_roll"] = None
    room["move"] = None
    room["log"] = ["New game. Player 1 starts."]
    room["version"] += 1
    room["updated"] = now()


class Handler(BaseHTTPRequestHandler):
    server_version = "SnakeLudo/1.0"

    def log_message(self, fmt, *args):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > 10000:
            return {}
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8", "ignore"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _static(self, path):
        path = unquote(path)
        if path in ("", "/"):
            path = "/index.html"
        target = os.path.realpath(os.path.join(ROOT, path.lstrip("/")))
        if not (target == ROOT or target.startswith(ROOT + os.sep)):
            return self._json(404, {"error": "Not found."})
        if not os.path.isfile(target):
            target = os.path.join(ROOT, "index.html")
            if not os.path.isfile(target):
                return self._json(404, {"error": "Not found."})
        ext = os.path.splitext(target)[1].lower()
        try:
            with open(target, "rb") as fh:
                body = fh.read()
        except OSError:
            return self._json(404, {"error": "Not found."})
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(ext, "application/octet-stream"))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def do_GET(self):
        u = urlparse(self.path)
        if not u.path.startswith("/game-api"):
            return self._static(u.path)

        q = parse_qs(u.query)
        rest = u.path[len("/game-api"):]
        if rest == "/health":
            return self._json(200, {"ok": True, "rooms": len(ROOMS), "time": int(now())})
        if rest == "/state":
            room = ROOMS.get(MAIN)
            if not room:
                return self._json(404, {"error": "Room not found."})
            token = (q.get("token") or [""])[0]
            with LOCK:
                return self._json(200, {"state": public(room, token)})
        return self._json(404, {"error": "Not found."})

    def do_POST(self):
        u = urlparse(self.path)
        if not u.path.startswith("/game-api"):
            return self._json(404, {"error": "Not found."})
        rest = u.path[len("/game-api"):]
        data = self._body()

        with LOCK:
            if rest == "/join":
                room, token, me, err = join(data.get("token"), data.get("name"))
                if err:
                    status = 409 if ("full" in err.lower() or "taken" in err.lower()) else 404
                    return self._json(status, {"error": err})
                return self._json(200, {
                    "room": room["code"], "token": token, "player": me,
                    "state": public(room, token),
                })
            if rest in ("/roll", "/reset", "/leave"):
                room = ROOMS.get(MAIN)
                if not room:
                    return self._json(404, {"error": "Room not found."})
                me = seat_of(room, data.get("token"))
                if me < 0:
                    return self._json(403, {"error": "You are not in this room."})
                if rest == "/leave":
                    leave(room, me)
                    return self._json(200, {"ok": True})
                if rest == "/reset":
                    reset(room)
                else:
                    err = roll(room, me)
                    if err:
                        return self._json(409, {"error": err})
                return self._json(200, {"state": public(room, data.get("token"))})
        return self._json(404, {"error": "Not found."})


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    shown = "localhost" if HOST in ("0.0.0.0", "127.0.0.1") else HOST
    print(f"Snake Ludo listening on http://{shown}:{PORT}", flush=True)
    print("Open that URL on two devices, or in two browser tabs.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
