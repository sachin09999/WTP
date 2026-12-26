import json
import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

DATA_DIR = Path(__file__).parent.parent / "data"
SITE_OVERRIDE_FILE = DATA_DIR / "site_override.json"


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    site_id: str
    site_name: str
    port: int
    stale_after_seconds: float

    # HiveMQ / MQTT broker
    mqtt_broker: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str
    mqtt_use_tls: bool

    # MQTT topics
    topic_sensors: str
    topic_controller_status: str
    topic_controller_action: str
    topic_agitator_status: str
    topic_agitator_action: str

    # Site feature flags
    enable_motor3: bool
    enable_valve: bool
    enable_ph3: bool
    enable_turbidity3: bool
    enable_motor_temp: bool
    enable_diagnostics: bool

    def public_dict(self) -> dict:
        data = asdict(self)
        data.pop("mqtt_password", None)
        data.pop("mqtt_username", None)
        return data


def _read_site_override() -> Optional[str]:
    try:
        if SITE_OVERRIDE_FILE.exists():
            data = json.loads(SITE_OVERRIDE_FILE.read_text(encoding="utf-8"))
            sid = str(data.get("site_id", "")).strip().lower()
            if sid in ("saudi", "uae"):
                return sid
    except Exception:
        pass
    return None


def save_site_override(site_id: str) -> str:
    norm = "uae" if site_id.strip().lower() in ("uae", "wafi", "dubai") else "saudi"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SITE_OVERRIDE_FILE.write_text(json.dumps({"site_id": norm}, indent=2), encoding="utf-8")
    return norm


def load_settings(override_site_id: Optional[str] = None) -> Settings:
    env_site_id = os.getenv("SITE_ID", "saudi").strip().lower()
    site_id = (override_site_id or _read_site_override() or env_site_id).strip().lower()
    is_uae = site_id in ("uae", "wafi", "dubai")
    # If the user switched site from the UI (different from .env SITE_ID),
    # use that site's canonical topics & flags instead of the other site's .env values.
    switched = site_id != env_site_id

    default_name = "Wafi (UAE) WTP" if is_uae else "Saudi WTP"
    default_sensors = "dts/wtp_uae/sensors" if is_uae else "dts/wtp/sensors"
    default_ctrl_prefix = "dts/wtp-uae" if is_uae else "dts/wtp"

    def _topic(env_name: str, default_val: str) -> str:
        return default_val if switched else os.getenv(env_name, default_val)

    def _flag(env_name: str, default_val: bool) -> bool:
        return default_val if switched else _bool_env(env_name, default_val)

    return Settings(
        site_id="uae" if is_uae else "saudi",
        site_name=default_name if switched else os.getenv("SITE_NAME", default_name),
        port=int(os.getenv("PORT", "8080")),
        stale_after_seconds=float(os.getenv("STALE_AFTER_SECONDS", "20")),
        mqtt_broker=os.getenv(
            "MQTT_BROKER", "5c0b21424f334243b66237dfd2f9b565.s1.eu.hivemq.cloud"
        ),
        mqtt_port=int(os.getenv("MQTT_PORT", "8883")),
        mqtt_username=os.getenv("MQTT_USERNAME", ""),
        mqtt_password=os.getenv("MQTT_PASSWORD", ""),
        mqtt_use_tls=_bool_env("MQTT_USE_TLS", True),
        topic_sensors=_topic("TOPIC_SENSORS", default_sensors),
        topic_controller_status=_topic(
            "TOPIC_CONTROLLER_STATUS", f"{default_ctrl_prefix}/wtp_controller/status"
        ),
        topic_controller_action=_topic(
            "TOPIC_CONTROLLER_ACTION", f"{default_ctrl_prefix}/wtp_controller/action"
        ),
        topic_agitator_status=_topic(
            "TOPIC_AGITATOR_STATUS", f"{default_ctrl_prefix}/agitator_1/status"
        ),
        topic_agitator_action=_topic(
            "TOPIC_AGITATOR_ACTION", f"{default_ctrl_prefix}/agitator_1/action"
        ),
        enable_motor3=_flag("ENABLE_MOTOR3", True),
        enable_valve=_flag("ENABLE_VALVE", True),
        enable_ph3=_flag("ENABLE_PH3", is_uae),
        enable_turbidity3=_flag("ENABLE_TURBIDITY3", is_uae),
        enable_motor_temp=_flag("ENABLE_MOTOR_TEMP", is_uae),
        enable_diagnostics=_flag("ENABLE_DIAGNOSTICS", is_uae),
    )


settings = load_settings()

