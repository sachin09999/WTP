import os
from dataclasses import dataclass, asdict
from dotenv import load_dotenv

load_dotenv()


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


def load_settings() -> Settings:
    site_id = os.getenv("SITE_ID", "saudi").strip().lower()
    is_uae = site_id in ("uae", "wafi", "dubai")

    default_name = "Wafi (UAE) WTP" if is_uae else "Saudi WTP"
    default_sensors = "dts/wtp_uae/sensors" if is_uae else "dts/wtp/sensors"
    default_ctrl_prefix = "dts/wtp-uae" if is_uae else "dts/wtp"

    return Settings(
        site_id=site_id,
        site_name=os.getenv("SITE_NAME", default_name),
        port=int(os.getenv("PORT", "8080")),
        stale_after_seconds=float(os.getenv("STALE_AFTER_SECONDS", "20")),
        mqtt_broker=os.getenv(
            "MQTT_BROKER", "5c0b21424f334243b66237dfd2f9b565.s1.eu.hivemq.cloud"
        ),
        mqtt_port=int(os.getenv("MQTT_PORT", "8883")),
        mqtt_username=os.getenv("MQTT_USERNAME", ""),
        mqtt_password=os.getenv("MQTT_PASSWORD", ""),
        mqtt_use_tls=_bool_env("MQTT_USE_TLS", True),
        topic_sensors=os.getenv("TOPIC_SENSORS", default_sensors),
        topic_controller_status=os.getenv(
            "TOPIC_CONTROLLER_STATUS", f"{default_ctrl_prefix}/wtp_controller/status"
        ),
        topic_controller_action=os.getenv(
            "TOPIC_CONTROLLER_ACTION", f"{default_ctrl_prefix}/wtp_controller/action"
        ),
        topic_agitator_status=os.getenv(
            "TOPIC_AGITATOR_STATUS", f"{default_ctrl_prefix}/agitator_1/status"
        ),
        topic_agitator_action=os.getenv(
            "TOPIC_AGITATOR_ACTION", f"{default_ctrl_prefix}/agitator_1/action"
        ),
        enable_motor3=_bool_env("ENABLE_MOTOR3", is_uae),
        enable_valve=_bool_env("ENABLE_VALVE", is_uae),
        enable_ph3=_bool_env("ENABLE_PH3", is_uae),
        enable_turbidity3=_bool_env("ENABLE_TURBIDITY3", is_uae),
        enable_motor_temp=_bool_env("ENABLE_MOTOR_TEMP", is_uae),
        enable_diagnostics=_bool_env("ENABLE_DIAGNOSTICS", is_uae),
    )


settings = load_settings()

