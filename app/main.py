import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import load_settings, save_site_override, settings
from app.mqtt_service import WTPMqttService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

STATIC_DIR = Path(__file__).parent / "static"
DATA_DIR = Path(__file__).parent.parent / "data"
STYLES_FILE = DATA_DIR / "widget_styles.json"
mqtt_service = WTPMqttService(settings)
ws_clients: set[WebSocket] = set()


def _load_styles() -> dict[str, dict[str, Any]]:
    try:
        if STYLES_FILE.exists():
            data = json.loads(STYLES_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception as exc:
        logging.warning("Failed to load widget styles: %s", exc)
    return {}


def _save_styles(styles: dict[str, dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STYLES_FILE.write_text(json.dumps(styles, indent=2), encoding="utf-8")


async def _broadcast(snapshot: dict) -> None:
    if not ws_clients:
        return
    dead: list[WebSocket] = []
    for ws in list(ws_clients):
        try:
            await ws.send_json(snapshot)
        except Exception:
            dead.append(ws)
    for ws in dead:
        ws_clients.discard(ws)


def _on_mqtt_update(snapshot: dict) -> None:
    if ws_clients:
        asyncio.create_task(_broadcast(snapshot))


@asynccontextmanager
async def lifespan(app: FastAPI):
    loop = asyncio.get_running_loop()
    mqtt_service.set_event_loop(loop)
    mqtt_service.add_listener(_on_mqtt_update)
    mqtt_service.start()
    yield
    mqtt_service.remove_listener(_on_mqtt_update)
    mqtt_service.stop()


app = FastAPI(title=settings.site_name, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class ControlRequest(BaseModel):
    state: Any


class SiteSwitchRequest(BaseModel):
    site_id: str


@app.get("/api/site")
async def get_site():
    return {
        "site_id": settings.site_id,
        "site_name": settings.site_name,
        "topic_sensors": settings.topic_sensors,
    }


@app.post("/api/site")
async def switch_site(req: SiteSwitchRequest):
    global settings
    raw = req.site_id.strip().lower()
    if raw not in ("saudi", "uae", "wafi", "dubai"):
        raise HTTPException(status_code=400, detail="site_id must be 'saudi' or 'uae'")
    norm = save_site_override(raw)
    settings = load_settings(norm)
    mqtt_service.switch_settings(settings)
    return {
        "ok": True,
        "site_id": settings.site_id,
        "site_name": settings.site_name,
        "topic_sensors": settings.topic_sensors,
    }


ALLOWED_WIDGETS = [
    {"id": "motor1", "group": "Controls", "label": "Transfer Pump 1 (Tank 1 → 2)", "w": 320, "h": 88},
    {"id": "motor2", "group": "Controls", "label": "Transfer Pump 2 (Tank 3 → 4)", "w": 320, "h": 88},
    {"id": "agitator", "group": "Controls", "label": "Agitator 1", "w": 320, "h": 88},
    {"id": "motor3", "group": "Controls", "label": "Alum Pump", "w": 320, "h": 88, "flag": "enable_motor3"},
    {"id": "valve", "group": "Controls", "label": "Sludge Pump", "w": 320, "h": 88, "flag": "enable_valve"},
    {"id": "tank1", "group": "Tanks", "label": "Raw Water Tank", "w": 310, "h": 154},
    {"id": "tank2", "group": "Tanks", "label": "Coagulation Tank", "w": 310, "h": 154},
    {"id": "tank3", "group": "Tanks", "label": "Filtered Water Tank", "w": 310, "h": 154},
    {"id": "tank4", "group": "Tanks", "label": "Supply Tank", "w": 310, "h": 154},
    {"id": "ph1", "group": "Water Quality", "label": "pH 1", "w": 250, "h": 80},
    {"id": "ph2", "group": "Water Quality", "label": "pH 2", "w": 250, "h": 80},
    {"id": "ph3", "group": "Water Quality", "label": "pH 3", "w": 250, "h": 80, "flag": "enable_ph3"},
    {"id": "turbidity1", "group": "Water Quality", "label": "Turbidity Tank 1", "w": 360, "h": 80},
    {"id": "turbidity2", "group": "Water Quality", "label": "Turbidity Tank 2", "w": 360, "h": 80},
    {"id": "turbidity3", "group": "Water Quality", "label": "Turbidity Tank 3", "w": 360, "h": 80, "flag": "enable_turbidity3"},
    {"id": "flow", "group": "Process", "label": "Flow Rate", "w": 320, "h": 80},
    {"id": "pressure", "group": "Process", "label": "Pressure", "w": 340, "h": 80},
    {"id": "vibration", "group": "Health", "label": "Pump Vibration", "w": 270, "h": 168},
    {"id": "status", "group": "System", "label": "Connection Status", "w": 380, "h": 54},
]
WIDGET_IDS = {w["id"] for w in ALLOWED_WIDGETS}


def _active_widgets() -> list[dict]:
    cfg = settings.public_dict()
    styles = _load_styles()
    result = []
    for w in ALLOWED_WIDGETS:
        flag = w.get("flag")
        if flag and not cfg.get(flag, False):
            continue
        custom = styles.get(w["id"], {})
        result.append(
            {
                **w,
                "w": int(custom.get("w", w["w"])),
                "h": int(custom.get("h", w["h"])),
                "style": custom,
                "path": f"/widget/{w['id']}",
            }
        )
    return result


class WidgetStylePayload(BaseModel):
    w: Optional[int] = None
    h: Optional[int] = None
    scale: Optional[float] = None
    titleScale: Optional[float] = None
    unitScale: Optional[float] = None
    opacity: Optional[float] = None
    blur: Optional[int] = None
    radius: Optional[int] = None
    accent: Optional[str] = None
    text: Optional[str] = None
    title: Optional[str] = None
    showIcon: Optional[bool] = None
    showBadge: Optional[bool] = None


NO_CACHE_HEADERS = {"Cache-Control": "no-store"}


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html", headers=NO_CACHE_HEADERS)


@app.get("/editor")
async def editor_page():
    return FileResponse(STATIC_DIR / "editor.html", headers=NO_CACHE_HEADERS)


@app.get("/widget/{widget_name}")
async def widget_page(widget_name: str):
    if widget_name not in WIDGET_IDS:
        raise HTTPException(status_code=404, detail=f"Unknown widget: {widget_name}")
    return FileResponse(STATIC_DIR / "widget.html", headers=NO_CACHE_HEADERS)


@app.get("/api/widgets")
async def list_widgets():
    return {"site_id": settings.site_id, "site_name": settings.site_name, "widgets": _active_widgets()}


@app.get("/api/widget-styles")
async def get_widget_styles():
    return _load_styles()


@app.put("/api/widget-styles/{widget_id}")
async def update_widget_style(widget_id: str, payload: WidgetStylePayload):
    if widget_id not in WIDGET_IDS:
        raise HTTPException(status_code=404, detail=f"Unknown widget: {widget_id}")
    styles = _load_styles()
    clean = {k: v for k, v in payload.model_dump().items() if v is not None}
    styles[widget_id] = clean
    _save_styles(styles)
    return {"ok": True, "widget_id": widget_id, "style": clean}


@app.post("/api/widget-styles/apply-all")
async def apply_style_to_all(payload: WidgetStylePayload):
    styles = _load_styles()
    # Apply only visual style properties to all widgets, preserving each widget's size & custom title.
    shared_keys = ("scale", "titleScale", "unitScale", "opacity", "blur", "radius", "accent", "text", "showIcon", "showBadge")
    shared = {k: v for k, v in payload.model_dump().items() if k in shared_keys and v is not None}
    for wid in WIDGET_IDS:
        existing = styles.get(wid, {})
        styles[wid] = {**existing, **shared}
    _save_styles(styles)
    return {"ok": True, "applied": shared}


@app.delete("/api/widget-styles/{widget_id}")
async def reset_widget_style(widget_id: str):
    if widget_id not in WIDGET_IDS:
        raise HTTPException(status_code=404, detail=f"Unknown widget: {widget_id}")
    styles = _load_styles()
    styles.pop(widget_id, None)
    _save_styles(styles)
    return {"ok": True, "widget_id": widget_id}


@app.get("/api/health")
async def health():
    snap = mqtt_service.snapshot()
    return {
        "status": "ok",
        "site_id": settings.site_id,
        "mqtt_connected": snap["mqtt"]["connected"],
        "sources": snap["health"],
    }


@app.get("/api/config")
async def get_config():
    return settings.public_dict()


@app.get("/api/state")
async def get_state():
    return mqtt_service.snapshot()


@app.post("/api/control/{target}")
async def control(target: str, req: ControlRequest):
    try:
        result = mqtt_service.publish_control(target, req.state)
        return {"ok": True, **result}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    ws_clients.add(ws)
    try:
        await ws.send_json(mqtt_service.snapshot())
        while True:
            # Keep connection alive; ignore client pings or send fresh snapshot
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_json(mqtt_service.snapshot())
    except WebSocketDisconnect:
        pass
    finally:
        ws_clients.discard(ws)

