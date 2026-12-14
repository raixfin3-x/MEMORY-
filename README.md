<div align="center">

<img src="assets/rihan-focus-theme.jpg" alt="RIHAN-MADE" width="100%" />

<br /><br />

# RIHAN-MADE

**Focus · Discipline · Growth**

A modular, asynchronous Python engine with a frosted-glass control panel for automated guild squad orchestration.

<br />

![Status](https://img.shields.io/badge/STATUS-ACTIVE-3ddc97?style=for-the-badge&labelColor=0b0d0a)
![Python](https://img.shields.io/badge/PYTHON-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white&labelColor=0b0d0a)
![aiohttp](https://img.shields.io/badge/RUNTIME-AIOHTTP-2c2c2c?style=for-the-badge&labelColor=0b0d0a)
![Stack](https://img.shields.io/badge/STACK-HTML%20%C2%B7%20CSS%20%C2%B7%20JS-e2c06d?style=for-the-badge&labelColor=0b0d0a)
![License](https://img.shields.io/badge/LICENSE-MIT-6b7280?style=for-the-badge&labelColor=0b0d0a)

<br />

[Overview](#overview) · [Highlights](#highlights) · [Architecture](#architecture) · [Quick Start](#quick-start) · [Configuration](#configuration) · [Credits](#credits-system) · [Roadmap](#roadmap)

<br />

<sub>Built with intent. Shipped with discipline.</sub>

</div>

---

## Overview

**RIHAN-MADE** is a single-process, async-first automation engine. It pairs a Python backend with a zero-dependency front-end so an operator can spin up isolated bot squads, watch them live, and control them from any browser — desktop or mobile.

The design principle is simple: **every squad is independent**. One squad failing, restarting, or idling never disturbs another. State is written to disk, the panel reflects it in real time, and the operator stays in control.

> [!NOTE]
> The project is built for self-hosting. Nothing leaves your machine except the outbound traffic the engine itself generates.

---

## Highlights

| Capability | Detail |
| :-- | :-- |
| **Isolated squads** | Each squad runs in its own task group with an independent lifecycle |
| **Async control plane** | `aiohttp` routing, non-blocking I/O, graceful shutdown |
| **Live telemetry** | Per-bot status, uptime, match counts and guild sync streamed to the panel |
| **Frosted-glass UI** | Responsive, mobile-first interface with a dark obsidian/champagne palette |
| **Session auth** | Signed cookie sessions with hashed credentials |
| **Credit ledger** | Per-account balance with coupon redemption and an unlimited-credit master switch |
| **Admin console** | User management, credit grants, coupon minting, notices |
| **Squad export** | One-tap download of squad credentials for hand-off |

---

## Architecture

```
                 ┌───────────────────────────────┐
                 │           Browser             │
                 │  Panel · Auth · Live polling  │
                 └───────────────┬───────────────┘
                                 │  HTTPS / JSON
                 ┌───────────────▼───────────────┐
                 │          aiohttp app          │
                 │  Routing · Sessions · Static  │
                 └───────────────┬───────────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        │                        │                        │
┌───────▼───────┐        ┌───────▼───────┐        ┌───────▼───────┐
│  Squad A      │        │  Squad B      │        │  Squad C      │
│  4 × bots     │        │  4 × bots     │        │  4 × bots     │
│  own tasks    │        │  own tasks    │        │  own tasks    │
└───────┬───────┘        └───────┬───────┘        └───────┬───────┘
        └────────────────────────┼────────────────────────┘
                                 │
                 ┌───────────────▼───────────────┐
                 │      br_engine · JSON store   │
                 └───────────────────────────────┘
```

Every squad owns its own task set. The engine never shares a mutable loop between squads, so restarts and failures stay contained.

---

## Tech Stack

| Layer | Choice |
| :-- | :-- |
| Runtime | Python 3.10+ |
| HTTP | `aiohttp` |
| Serialization | `protobuf` |
| Front-end | HTML5 · CSS3 · vanilla JavaScript |
| Storage | Flat JSON store (`users.json`, `bots.json`) |
| Auth | Cookie sessions, hashed passwords |

---

## Quick Start

```bash
# 1 · Clone
git clone https://github.com/RIHANxfin3-x/RIHAN-MADE.git
cd RIHAN-MADE

# 2 · Isolate
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# 3 · Install
pip install -r requirements.txt

# 4 · Configure
cp .env.example .env           # then fill in the values below

# 5 · Run
python app.py
```

The panel is served on `http://localhost:8000`. Register the first account, then promote it to admin.

---

## Configuration

| Variable | Required | Description |
| :-- | :--: | :-- |
| `PORT` | no | Listen port (default `8000`) |
| `SECRET_KEY` | **yes** | Session signing key — use a long random string |
| `ADMIN_USER` | no | Bootstrap admin username |
| `ADMIN_PASS` | no | Bootstrap admin password |

Never commit `.env`. Rotate `SECRET_KEY` after any leak — it invalidates all sessions.

---

## Credits System

Credits gate squad launches: one credit per bot. New accounts start with `20`.

**Unlimited mode** is a single master switch in `app.py`:

```python
# True  → nothing is deducted, nothing is blocked
# False → normal ledger behaviour
UNLIMITED_CREDITS = True
```

When enabled the panel renders the balance as `∞`, the launch button never disables, and `api_start_guild` skips both the balance check and the deduction. Flip it to `False` to restore the ledger without touching anything else.

---

## Project Structure

```
RIHAN-MADE/
├── app.py                  # aiohttp app · routes · auth · credits
├── br_engine.py            # squad runtime
├── requirements.txt
├── assets/                 # theme artwork, static media
├── templates/
│   ├── index.html
│   ├── login.html
│   ├── dashboard.html
│   └── admin.html
└── README.md
```

---

## Deployment

Any host that runs a persistent Python process works — Render, RIHANlway, Fly.io, a VPS.

1. Set the start command to `python app.py`.
2. Add `SECRET_KEY` (and `PORT` if the platform requires it) as environment secrets.
3. Mount a persistent volume for the JSON store — **without it, accounts and squads reset on every deploy.**
4. Put the app behind HTTPS.

---

## Security

- Keep `SECRET_KEY` and any API tokens in environment variables only.
- Serve exclusively over HTTPS in production.
- Back up the JSON store before upgrades.
- Keep dependencies current — `pip list --outdated` is your friend.
- Restrict the admin route at the edge if the panel is public.

---

## Roadmap

- [x] Isolated multi-squad runtime
- [x] Live telemetry panel
- [x] Coupon and credit ledger
- [x] Unlimited-credit master switch
- [ ] SQLite migration for the JSON store
- [ ] Per-squad scheduling windows
- [ ] Webhook notifications on squad failure

---

## Contributing

```bash
git checkout -b feat/your-feature
# commit, push, open a pull request
```

Keep pull requests scoped. One concern per PR. Match the existing style; no drive-by reformatting.

---

## Developer

<div align="center">

**RIHAN-MADE PROJECT**

*Focus is the key. Discipline is the path.*

[![GitHub](https://img.shields.io/badge/GITHUB-RIHANXFIN3--X-181717?style=for-the-badge&logo=github&logoColor=white&labelColor=0b0d0a)](https://github.com/RIHANxfin3-x)
[![Repo](https://img.shields.io/badge/REPOSITORY-RIHAN--MADE-e2c06d?style=for-the-badge&logo=github&logoColor=white&labelColor=0b0d0a)](https://github.com/RIHANxfin3-x/RIHAN-MADE)

</div>

---

## License

Released under the **MIT License**. See [`LICENSE`](LICENSE) for the full text.

## Disclaimer

Provided for educational and authorized development use. Operators are responsible for complying with the terms of any third-party service the engine connects to.

<div align="center">

<sub>© 2026 RIHAN-MADE · Made with focus. Powered by discipline.</sub>

</div>
