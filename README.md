# RIHAN MADE v2

BR Rank squad engine. Isolated bot squads, guest provisioning, guild glory telemetry.
Built for OB56 (client `1.134.21`).

## Structure

```
app.py            web layer + routes + auth + credits
engine.py         protocol: login, gateway, squad, UDP match, guild sync
config.py         version layer (live-resolved, 10 min cache, OB56 fallback)
guest_generator.py guest account minting
templates/        UI (index, login, dashboard, admin)
*_pb2.py          protobuf descriptors — do not edit
```

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ADMIN_PASSWORD=changeme
python app.py
```

Panel: `http://localhost:8000` · Admin: `/admin`

## Deploy

1. Env: `ADMIN_PASSWORD`, `PYTHON_VERSION=3.12.9`
2. Disk mount `/opt/render/project/src` (1GB) — without it squads reset on deploy
3. Start `python app.py`

## Version bumps

`config.py` resolves `latest_release_version`, `remote_version` and `vercfg_sign`
from the live version endpoint every 10 minutes. When Garena ships a new OB,
only the three constants at the top of `config.py` need refreshing.

## License

MIT