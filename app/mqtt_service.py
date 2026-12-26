import asyncio
import json
import logging
import ssl
import threading
import time
from typing import Any, Callable, Optional

import paho.mqtt.client as mqtt

from app.config import Settings

logger = logging.getLogger("wtp.mqtt")


class WTPMqttService:
    """Thread-safe MQTT subscriber/publisher tracking live WTP state."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = threading.Lock()
        self._connected = False
        self._last_error: Optional[str] = None
        self._listeners: list[Callable[[dict], None]] = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        self._state: dict[str, Any] = {
            "sensors": None,
            "sensors_updated_at": None,
            "controller": None,
            "controller_updated_at": None,
            "agitator": None,
            "agitator_updated_at": None,
            "last_action": None,
        }

        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"wtp-dashboard-{settings.site_id}-{int(time.time())}",
        )
        if settings.mqtt_username:
            self._client.username_pw_set(
                settings.mqtt_username, settings.mqtt_password
            )
        if settings.mqtt_use_tls:
            self._client.tls_set(tls_version=ssl.PROTOCOL_TLS_CLIENT)

        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def add_listener(self, callback: Callable[[dict], None]) -> None:
        self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[dict], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def start(self) -> None:
        try:
            self._client.connect_async(
                self.settings.mqtt_broker, self.settings.mqtt_port, keepalive=60
            )
            self._client.loop_start()
            logger.info(
                "MQTT starting for %s -> %s:%s",
                self.settings.site_id,
                self.settings.mqtt_broker,
                self.settings.mqtt_port,
            )
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            logger.exception("Failed to start MQTT client")

    def stop(self) -> None:
        try:
            self._client.loop_stop()
            self._client.disconnect()
        except Exception:
            pass

    def switch_settings(self, new_settings: Settings) -> None:
        old_topics = [
            self.settings.topic_sensors,
            self.settings.topic_controller_status,
            self.settings.topic_agitator_status,
        ]
        self.settings = new_settings
        with self._lock:
            self._state = {
                "sensors": None,
                "sensors_updated_at": None,
                "controller": None,
                "controller_updated_at": None,
                "agitator": None,
                "agitator_updated_at": None,
                "last_action": None,
            }
            is_connected = self._connected

        if is_connected:
            try:
                self._client.unsubscribe(old_topics)
            except Exception:
                pass
            new_topics = [
                (new_settings.topic_sensors, 1),
                (new_settings.topic_controller_status, 1),
                (new_settings.topic_agitator_status, 1),
            ]
            self._client.subscribe(new_topics)
            logger.info("Switched site to %s; subscribed to %s", new_settings.site_id, [t[0] for t in new_topics])

        self._notify()

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        ok = not reason_code.is_failure
        with self._lock:
            self._connected = ok
            self._last_error = None if ok else str(reason_code)

        if ok:
            topics = [
                (self.settings.topic_sensors, 1),
                (self.settings.topic_controller_status, 1),
                (self.settings.topic_agitator_status, 1),
            ]
            client.subscribe(topics)
            logger.info("MQTT connected; subscribed to %s", [t[0] for t in topics])
        else:
            logger.error("MQTT connect failed: %s", reason_code)

        self._notify()

    def _on_disconnect(
        self, client, userdata, disconnect_flags, reason_code, properties
    ) -> None:
        with self._lock:
            self._connected = False
            if reason_code.is_failure:
                self._last_error = str(reason_code)
        logger.warning("MQTT disconnected: %s", reason_code)
        self._notify()

    def _on_message(self, client, userdata, msg) -> None:
        topic = msg.topic
        now = time.time()
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("Invalid JSON on %s: %s", topic, exc)
            return

        updated = False
        with self._lock:
            if topic == self.settings.topic_sensors:
                self._state["sensors"] = payload
                self._state["sensors_updated_at"] = now
                updated = True
            elif topic == self.settings.topic_controller_status:
                self._state["controller"] = payload
                self._state["controller_updated_at"] = now
                updated = True
            elif topic == self.settings.topic_agitator_status:
                self._state["agitator"] = payload
                self._state["agitator_updated_at"] = now
                updated = True

        if updated:
            self._notify()

    def publish_control(self, target: str, value: Any) -> dict:
        if target == "agitator":
            topic = self.settings.topic_agitator_action
            body = {"motor": bool(value)}
        elif target == "motor1":
            topic = self.settings.topic_controller_action
            body = {"motor1": bool(value)}
        elif target == "motor2":
            topic = self.settings.topic_controller_action
            body = {"motor2": bool(value)}
        elif target == "motor3":
            if not self.settings.enable_motor3:
                raise PermissionError("motor3 is disabled for this site")
            topic = self.settings.topic_controller_action
            body = {"motor3": bool(value)}
        elif target == "valve":
            if not self.settings.enable_valve:
                raise PermissionError("valve is disabled for this site")
            state_str = str(value).strip().lower()
            if state_str not in ("open", "close"):
                raise ValueError("valve value must be 'open' or 'close'")
            topic = self.settings.topic_controller_action
            body = {"valve": state_str}
        else:
            raise ValueError(f"Unknown control target: {target}")

        payload_str = json.dumps(body)
        info = self._client.publish(topic, payload_str, qos=1)
        action_record = {
            "target": target,
            "topic": topic,
            "payload": body,
            "rc": info.rc,
            "sent_at": time.time(),
        }
        with self._lock:
            self._state["last_action"] = action_record
        self._notify()
        return action_record

    def snapshot(self) -> dict:
        now = time.time()
        stale = self.settings.stale_after_seconds
        with self._lock:
            def age(ts: Optional[float]) -> Optional[float]:
                return round(now - ts, 1) if ts is not None else None

            def online(ts: Optional[float]) -> bool:
                return ts is not None and (now - ts) <= stale

            sensors_ts = self._state["sensors_updated_at"]
            ctrl_ts = self._state["controller_updated_at"]
            agit_ts = self._state["agitator_updated_at"]

            return {
                "site_id": self.settings.site_id,
                "site_name": self.settings.site_name,
                "server_time": now,
                "mqtt": {
                    "connected": self._connected,
                    "broker": self.settings.mqtt_broker,
                    "last_error": self._last_error,
                },
                "health": {
                    "sensors": {"online": online(sensors_ts), "age_s": age(sensors_ts)},
                    "controller": {"online": online(ctrl_ts), "age_s": age(ctrl_ts)},
                    "agitator": {"online": online(agit_ts), "age_s": age(agit_ts)},
                },
                "sensors": self._state["sensors"],
                "controller": self._state["controller"],
                "agitator": self._state["agitator"],
                "last_action": self._state["last_action"],
            }

    def _notify(self) -> None:
        if not self._listeners:
            return
        snap = self.snapshot()
        for cb in list(self._listeners):
            if self._loop and self._loop.is_running():
                self._loop.call_soon_threadsafe(cb, snap)
            else:
                cb(snap)

