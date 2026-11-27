# 🐍 Snake Ludo

**Snake Ludo** (snakes & ladders) for two players, online. Roll the die, climb
the ladders, dodge the snakes, and be the first to land **exactly** on 100.
Both players just open the same link — no codes, no accounts, no app.

<p align="center">
  <img src="docs/gameplay.png" width="42%" alt="Snake Ludo board mid-game">
  <img src="docs/how-to-play.png" width="42%" alt="Waiting screen with the How to play panel">
</p>

<p align="center">
  <a href="https://raisa.usayeed.com/games/ludo/"><b>▶ Live demo</b></a>
</p>

---

## What it is

- **Two players, one shared room.** The board appears on both screens as soon as
  the second player joins.
- **Server-authoritative dice.** The server rolls and moves the tokens, so the two
  phones can never drift apart or disagree about a result.
- **Animated moves.** Tokens step square by square, then slide down a snake or
  climb a ladder with a short pause.
- **Live status.** Turn badge, player positions, connection state and a game log.
- **Zero dependencies.** One HTML file and one Python file. Python 3.8+, stdlib only.
- **Phone-first.** Designed for two phones or a phone and a laptop.

---

## How to play

1. **Open the same URL on two devices.** The first player waits; the second player
   starts the board. Player 1 is red, Player 2 is blue.
2. **Roll on your turn.** Tap **Roll**. Your token moves that many squares.
3. **Ladders climb.** Land on the foot of a ladder and you jump to its top.
4. **Snakes slide.** Land on a snake's head and you drop to its tail.
5. **A 6 gives another roll.**
6. **Win by landing exactly on 100.** If your roll would overshoot 100, you stay
   where you are and the turn passes.

**Testing alone?** Open the game in a normal window and in a private/incognito
window — you play both colours.

### The board

Ladders (foot → top):
`1→38`, `4→14`, `9→31`, `21→42`, `28→84`, `36→44`, `51→67`, `71→91`, `80→100`

Snakes (head → tail):
`16→6`, `47→26`, `49→11`, `56→53`, `62→19`, `64→60`, `87→24`, `93→73`, `95→75`, `98→78`

---

## Run it locally

```bash
python3 server.py
```

Open <http://localhost:8000>. To play across devices, open
`http://<your-computer-ip>:8000` on both phones (same Wi-Fi).

| Variable | Default | Meaning |
| --- | --- | --- |
| `HOST` | `0.0.0.0` | Interface to bind |
| `PORT` | `8000` | TCP port |

```bash
PORT=8080 python3 server.py
```

> On Windows use `set PORT=8080` (cmd) or `$env:PORT=8080` (PowerShell).

---

## Host it on a VPS

```bash
sudo mkdir -p /opt/snake-ludo
sudo cp -r ./* /opt/snake-ludo/
sudo cp deploy/snake-ludo.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now snake-ludo
```

The unit listens on `127.0.0.1:5003`. Add this inside an nginx `server` block:

```nginx
location / {
    proxy_pass http://127.0.0.1:5003;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
}
```

Reload nginx: `sudo nginx -t && sudo systemctl reload nginx`.

### Docker

```bash
docker build -t snake-ludo .
docker run -d -p 8000:8000 --name snake-ludo snake-ludo
```

---

## How it works

```
Browser (Player 1) ─┐
                    ├─ HTTP polling every 750 ms ─►  server.py  ─►  one in-memory room
Browser (Player 2) ─┘                                  │
                                                       ├─ owns the dice
                                                       ├─ owns board positions
                                                       └─ resolves snakes, ladders, overshoot
```

- `POST /game-api/roll` rolls on the server only when it is that player's turn.
- The response includes the full new state, including an animated `path` the client
  replays step by step before the jump.
- A **6** keeps the turn; an **overshoot** past 100 passes the turn.
- The first player to reach **100 exactly** wins.

---

## Project structure

```
.
├── index.html               # board rendering, token animation, dice, game log
├── server.py                # stdlib server + authoritative dice and rules
├── Dockerfile
├── deploy/
│   ├── snake-ludo.service   # systemd unit for a VPS
│   └── nginx.conf           # reverse-proxy snippet
└── docs/                    # screenshots used by this README
```

### API

| Method | Path | Body / query | Purpose |
| --- | --- | --- | --- |
| `GET` | `/game-api/health` | — | health check |
| `GET` | `/game-api/state` | `?room=MAIN&token=` | current board state |
| `POST` | `/game-api/join` | `{room, token?, name?}` | join / reconnect |
| `POST` | `/game-api/roll` | `{room, token}` | roll for the current player |
| `POST` | `/game-api/reset` | `{room, token}` | start a new game |
| `POST` | `/game-api/leave` | `{room, token}` | free your seat |

---

## Customising

| Where | What | Default |
| --- | --- | --- |
| `server.py` | `SNAKES` | 10 snakes |
| `server.py` | `LADDERS` | 9 ladders |
| `index.html` | `SNAKES`, `LADDERS` | must match the server |
| `index.html` | `--p1`, `--p2`, `--snake`, `--lad` | red, blue, purple, brown |

To make a faster or slower game, change the snake/ladder maps in **both** files
(the server judges moves, the client draws the board).

---

## Limits (by design)

- One shared match per server.
- Rooms are in memory: restarting the service ends the current game.
- If a player closes the tab, their seat is freed after two minutes of inactivity.
- No chat, spectators, or persistent score history.

---

## License

MIT — see [LICENSE](LICENSE).
