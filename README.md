# Water Treatment Plant — Unified Live Dashboard

Single codebase for **both Saudi WTP and Wafi (UAE) WTP**. Deploy the exact same folder on each mini PC and select the site with `.env`.

## Tech Stack
- **Backend:** Python 3.12, FastAPI, Uvicorn, `paho-mqtt` (TLS HiveMQ), WebSockets
- **Frontend:** Vanilla HTML/CSS/JS (no build step, live WebSocket updates)
- **Deployment:** Single Docker container via Docker Compose

## Quick Start

### On Saudi WTP mini PC (Dashboard + Auto-Start Sensor Collector on Boot)
```bash
cp .env.saudi .env
# Edit MQTT_PASSWORD in .env
sudo systemctl enable docker
sudo docker compose --profile saudi-collector up -d --build
```
Both `wtp_dashboard` and `wtp_saudi_collector` use `restart: unless-stopped`, so they start automatically every time the mini PC boots and restart automatically if a process crashes.

View live sensor logs anytime:
```bash
sudo docker logs -f wtp_saudi_collector
```

### On Wafi (UAE) mini PC
```bash
cp .env.uae .env
# Edit MQTT_PASSWORD in .env
sudo systemctl enable docker
sudo docker compose up -d --build
```

Open `http://<mini-pc-ip>:8080`.

## API Endpoints
- `GET /` — Live widget dashboard
- `GET /api/health` — Service & MQTT source freshness
- `GET /api/config` — Active site name, topics, and feature flags
- `GET /api/state` — Latest sensor, controller, and agitator snapshot
- `POST /api/control/{target}` — Publish action (`motor1`, `motor2`, `motor3`, `agitator`, `valve`) with `{"state": true | false | "open" | "close"}`
- `WS /ws` — Real-time JSON push stream

