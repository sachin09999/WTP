import json
import os
import ssl
import time
from datetime import datetime

import paho.mqtt.client as mqtt
from dotenv import load_dotenv
from pymodbus.client import ModbusSerialClient

load_dotenv()

# ==========================================================
# SAUDI WTP - ORIGINAL SAUDI CONFIGURATION + FAST DIAGNOSTICS
# Credentials & topics are loaded from .env (with Saudi defaults).
# ==========================================================

# ---------------- HiveMQ ----------------
BROKER = os.getenv(
    "MQTT_BROKER", "5c0b21424f334243b66237dfd2f9b565.s1.eu.hivemq.cloud"
)
PORT = int(os.getenv("MQTT_PORT", "8883"))
USERNAME = os.getenv("MQTT_USERNAME", "")
PASSWORD = os.getenv("MQTT_PASSWORD", "")
TOPIC = os.getenv("TOPIC_SENSORS", "dts/wtp/sensors")
CONTROL_TOPIC = os.getenv("TOPIC_CONTROLLER_ACTION", "dts/wtp/wtp_controller/action")

FLOW_STATUS_TOPIC = os.getenv("TOPIC_AGITATOR_STATUS", "dts/wtp/agitator_1/status")
PUMP_STATUS_TOPIC = os.getenv(
    "TOPIC_CONTROLLER_STATUS", "dts/wtp/wtp_controller/status"
)
FLOW_FOR_MAX_ESTIMATED_PRESSURE_LPM = 3.0
MAX_ESTIMATED_PRESSURE_BAR = 4.0
PRESSURE_SMOOTHING_ALPHA = 0.95
FLOW_STATUS_TIMEOUT_SECONDS = 15.0

latest_flow_rate_lpm = 0.0
latest_total_liters = 0.0
latest_esp32_motor_state = False
last_flow_message_time = None
latest_pump_motor1_state = False
latest_pump_motor2_state = False
last_pump_status_time = None
estimated_pressure_bar = 0.0

# ---------------- Saudi Modbus ports ----------------
com5 = ModbusSerialClient(port="/dev/ttyACM0", baudrate=9600, timeout=1, retries=0)
com10 = ModbusSerialClient(port="/dev/ttyACM2", baudrate=4800, timeout=0.6)
com9 = ModbusSerialClient(port="/dev/ttyACM1", baudrate=9600, timeout=0.6)
com11 = ModbusSerialClient(port="/dev/ttyACM3", baudrate=9600, timeout=2)
com18 = ModbusSerialClient(port="/dev/ttyUSB0", baudrate=9600, timeout=2)

# ---------------- Saudi tank configuration ----------------
tank_ids = {
    "tank1": 5,
    "tank2": 4,
    "tank3": 2,
    "tank4": 3,
}

tank_height = {
    "tank1": 97,
    "tank2": 87,
    "tank3": 83,
    "tank4": 85,
}

scale_factor = {
    "tank1": 1.10,
    "tank2": 1.12,
    "tank3": 1.60,
    "tank4": 1.40,
}

last_values = {}

# ==========================================================
# AUTOMATIC CONTROL - SAME CONCEPT AS DUBAI / WAFI
# ==========================================================
TANK1_START_PERCENT = 65.0
TANK1_LOW_PERCENT = 45.0
TANK2_CUTOFF_PERCENT = 60.0

TANK3_START_PERCENT = 60.0
TANK3_LOW_PERCENT = 35.0
TANK4_CUTOFF_PERCENT = 60.0

MOTOR_START_DELAY = 5.0
MAX_ALLOWED_SENSOR_ERRORS = 2

sensor_error_count = {
    "tank1": 0,
    "tank2": 0,
    "tank3": 0,
    "tank4": 0,
}

motor1_state = False
motor2_state = False
motor1_start_timer = None
motor2_start_timer = None

_MODBUS_DEVICE_KEYWORD = {}


def _modbus_port_name(client):
    port = getattr(client, "port", None)
    if port:
        return str(port)
    comm = getattr(client, "comm_params", None)
    port = getattr(comm, "port", None) if comm is not None else None
    return str(port) if port else "unknown"


def read_regs(client_modbus, sid, addr, count):
    if client_modbus is None:
        return None

    client_key = id(client_modbus)
    port_name = _modbus_port_name(client_modbus)
    cached = _MODBUS_DEVICE_KEYWORD.get(client_key)

    candidates = [(cached, {cached: sid})] if cached else [
        (keyword, {keyword: sid})
        for keyword in ("device_id", "slave", "unit")
    ]

    last_error = "No response"
    started = time.perf_counter()
    for keyword, kwargs in candidates:
        try:
            rr = client_modbus.read_holding_registers(
                address=addr, count=count, **kwargs
            )
        except TypeError as exc:
            last_error = f"{keyword} unsupported: {exc}"
            continue
        except Exception as exc:
            last_error = str(exc)
            if cached:
                break
            continue

        if rr is not None and not rr.isError() and hasattr(rr, "registers"):
            _MODBUS_DEVICE_KEYWORD[client_key] = keyword
            elapsed = time.perf_counter() - started
            print(
                f"[MODBUS OK] port={port_name} slave={sid} FC03 "
                f"reg={addr} count={count} keyword={keyword} "
                f"elapsed={elapsed:.3f}s values={rr.registers}"
            )
            return rr.registers

        last_error = str(rr) if rr is not None else "empty response"
        if cached:
            break

    elapsed = time.perf_counter() - started
    print(
        f"[MODBUS FAIL] port={port_name} slave={sid} FC03 "
        f"reg={addr} count={count} elapsed={elapsed:.3f}s "
        f"last_error={last_error}"
    )
    return None


def water_air_calc(total, air):
    air = max(0, min(total, air))
    water = total - air
    return water, air


def send_motor_command(motor_name, state):
    command = json.dumps({motor_name: state})
    try:
        result = client.publish(CONTROL_TOPIC, command, qos=1)
        print(
            f"[AUTO CONTROL] {motor_name.upper()} "
            f"{'ON' if state else 'OFF'} -> {command} "
            f"(MQTT rc={result.rc})"
        )
    except Exception as e:
        print(f"[MOTOR COMMAND ERROR] {motor_name}: {e}")


print("Connecting Modbus...")
for name, serial_path, modbus_client in [
    ("Tank/Ultrasonic", "/dev/ttyACM0", com5),
    ("pH/Vibration", "/dev/ttyACM2", com10),
    ("Pressure", "/dev/ttyACM1", com9),
    ("Turbidity 1", "/dev/ttyACM3", com11),
    ("Turbidity 2", "/dev/ttyUSB0", com18),
]:
    try:
        if modbus_client.connect():
            print(f"[MODBUS] Connected: {name} -> {serial_path}")
        else:
            print(f"[MODBUS] Connection failed: {name} -> {serial_path}")
    except Exception as e:
        print(f"[MODBUS] Connection error: {name} ({serial_path}): {e}")


def on_flow_status_message(mqtt_client, userdata, msg):
    global latest_flow_rate_lpm, latest_total_liters
    global latest_esp32_motor_state, last_flow_message_time
    global latest_pump_motor1_state, latest_pump_motor2_state
    global last_pump_status_time

    try:
        status = json.loads(msg.payload.decode("utf-8"))

        if msg.topic == FLOW_STATUS_TOPIC:
            flow_value = float(status.get("flow_rate_lpm", 0.0))
            total_value = float(status.get("total_liters", latest_total_liters))

            latest_flow_rate_lpm = max(0.0, flow_value)
            latest_total_liters = max(0.0, total_value)
            latest_esp32_motor_state = bool(status.get("motor", False))
            last_flow_message_time = time.time()

            print(
                f"[FLOW MQTT] Agitator motor={'ON' if latest_esp32_motor_state else 'OFF'} | "
                f"Flow={latest_flow_rate_lpm:.3f} L/min | "
                f"Total={latest_total_liters:.3f} L"
            )

        elif msg.topic == PUMP_STATUS_TOPIC:
            latest_pump_motor1_state = bool(status.get("motor1", False))
            latest_pump_motor2_state = bool(status.get("motor2", False))
            last_pump_status_time = time.time()
            print(
                f"[PUMP MQTT] Motor1={'ON' if latest_pump_motor1_state else 'OFF'} | "
                f"Motor2={'ON' if latest_pump_motor2_state else 'OFF'}"
            )

    except (ValueError, TypeError, json.JSONDecodeError) as e:
        print(f"[MQTT STATUS] Invalid payload on {msg.topic}: {e}")


def on_mqtt_connect(mqtt_client, userdata, flags, rc, properties=None):
    try:
        mqtt_client.subscribe(FLOW_STATUS_TOPIC, qos=1)
        mqtt_client.subscribe(PUMP_STATUS_TOPIC, qos=1)
        print(f"[MQTT] Subscribed to flow topic: {FLOW_STATUS_TOPIC}")
        print(f"[MQTT] Subscribed to pump status topic: {PUMP_STATUS_TOPIC}")
    except Exception as e:
        print("[MQTT] Flow subscription error:", e)


try:
    client = mqtt.Client()
    if USERNAME:
        client.username_pw_set(USERNAME, PASSWORD)
    client.tls_set(tls_version=ssl.PROTOCOL_TLS)
    client.on_message = on_flow_status_message
    client.on_connect = on_mqtt_connect
    client.connect(BROKER, PORT)
    client.loop_start()
    print("[MQTT] Connected")
except Exception as e:
    print("[MQTT] Connection error:", e)
    raise

print("[AUTO CONTROL] Enabled")
print("[AUTO CONTROL] Motor 1: Tank 1 -> Tank 2")
print("[AUTO CONTROL] Motor 2: Tank 3 -> Tank 4")

while True:
    try:
        data = {"timestamp": datetime.now().isoformat()}

        # pH 1
        ph1 = read_regs(com10, 1, 0, 2)
        if ph1:
            value = ph1[0] / 100
            temp = ph1[1] / 10
            if value <= 0 or value > 14:
                value = 6.5
            data["ph1"] = round(value, 2)
            data["ph1_temp"] = round(temp, 1)
        else:
            data["ph1"] = 0
            data["ph1_temp"] = 0

        # pH 2
        ph2 = read_regs(com10, 2, 0, 2)
        if ph2:
            value = ph2[0] / 100
            temp = ph2[1] / 10
            if value <= 0 or value > 14:
                value = 6.5
            data["ph2"] = round(value, 2)
            data["ph2_temp"] = round(temp, 1)
        else:
            data["ph2"] = 0
            data["ph2_temp"] = 0

        # Vibration
        velocity_regs = read_regs(com10, 3, 0, 1)
        acceleration_regs = read_regs(com10, 3, 9, 1)
        print(
            f"[VIBRATION RAW] port=/dev/ttyACM2 slave=3 "
            f"velocity_reg0={velocity_regs} acceleration_reg9={acceleration_regs}"
        )
        data["velocity"] = 0.0
        data["acceleration"] = 0.0
        data["displacement"] = 0
        data["frequency"] = 0

        # Tanks
        tank_water = {}
        for name in tank_ids:
            data[f"{name}_capacity_mm"] = tank_height[name]
            data[f"{name}_sensor_ok"] = False
            data[f"{name}_water_filled_mm"] = None
            data[f"{name}_available_distance_mm"] = None

        for name, sid in tank_ids.items():
            regs = read_regs(com5, sid, 257, 1)
            time.sleep(0.2)

            if regs:
                sensor_error_count[name] = 0
                raw = regs[0]
                print(f"{name} Raw Distance = {raw}")

                if raw == 0 or raw > 150:
                    distance = last_values.get(name, tank_height[name])
                else:
                    distance = int(raw * scale_factor[name])
                    distance = max(0, min(distance, tank_height[name]))
                    last_values[name] = distance

                water, air = water_air_calc(tank_height[name], distance)
                tank_water[name] = water

                data[name] = air
                data[f"{name}_water_filled_mm"] = water
                data[f"{name}_available_distance_mm"] = air
                data[f"{name}_capacity_mm"] = tank_height[name]
                data[f"{name}_sensor_ok"] = True
            else:
                sensor_error_count[name] += 1
                print(
                    f"[AUTO CONTROL WARNING] {name} (Slave ID {sid}) read failed. "
                    f"Consecutive failures: {sensor_error_count[name]}"
                )

        # Auto control Motor 1
        m1_sensor_failed = (
            sensor_error_count["tank1"] >= MAX_ALLOWED_SENSOR_ERRORS
            or sensor_error_count["tank2"] >= MAX_ALLOWED_SENSOR_ERRORS
        )
        if m1_sensor_failed:
            motor1_start_timer = None
            if motor1_state:
                send_motor_command("motor1", False)
                motor1_state = False
        elif "tank1" in tank_water and "tank2" in tank_water:
            t1_pct = tank_water["tank1"] / tank_height["tank1"] * 100.0
            t2_pct = tank_water["tank2"] / tank_height["tank2"] * 100.0
            if t2_pct >= TANK2_CUTOFF_PERCENT or t1_pct < TANK1_LOW_PERCENT:
                motor1_start_timer = None
                if motor1_state:
                    send_motor_command("motor1", False)
                    motor1_state = False
            elif t1_pct >= TANK1_START_PERCENT and t2_pct < TANK2_CUTOFF_PERCENT:
                if not motor1_state:
                    if motor1_start_timer is None:
                        motor1_start_timer = time.time()
                    elif time.time() - motor1_start_timer >= MOTOR_START_DELAY:
                        send_motor_command("motor1", True)
                        motor1_state = True
                        motor1_start_timer = None
                else:
                    motor1_start_timer = None
            else:
                motor1_start_timer = None
        else:
            motor1_start_timer = None

        # Auto control Motor 2
        m2_sensor_failed = (
            sensor_error_count["tank3"] >= MAX_ALLOWED_SENSOR_ERRORS
            or sensor_error_count["tank4"] >= MAX_ALLOWED_SENSOR_ERRORS
        )
        if m2_sensor_failed:
            motor2_start_timer = None
            if motor2_state:
                send_motor_command("motor2", False)
                motor2_state = False
        elif "tank3" in tank_water and "tank4" in tank_water:
            t3_pct = tank_water["tank3"] / tank_height["tank3"] * 100.0
            t4_pct = tank_water["tank4"] / tank_height["tank4"] * 100.0
            if t4_pct >= TANK4_CUTOFF_PERCENT or t3_pct < TANK3_LOW_PERCENT:
                motor2_start_timer = None
                if motor2_state:
                    send_motor_command("motor2", False)
                    motor2_state = False
            elif t3_pct >= TANK3_START_PERCENT and t4_pct < TANK4_CUTOFF_PERCENT:
                if not motor2_state:
                    if motor2_start_timer is None:
                        motor2_start_timer = time.time()
                    elif time.time() - motor2_start_timer >= MOTOR_START_DELAY:
                        send_motor_command("motor2", True)
                        motor2_state = True
                        motor2_start_timer = None
                else:
                    motor2_start_timer = None
            else:
                motor2_start_timer = None
        else:
            motor2_start_timer = None

        # Motor states
        pump_status_fresh = (
            last_pump_status_time is not None
            and (time.time() - last_pump_status_time) <= FLOW_STATUS_TIMEOUT_SECONDS
        )
        data["motor1"] = latest_pump_motor1_state if pump_status_fresh else motor1_state
        data["motor2"] = latest_pump_motor2_state if pump_status_fresh else motor2_state

        # Pressure (real raw + flow-linked estimate)
        pressure = read_regs(com9, 1, 0, 1)
        if pressure is not None and len(pressure) >= 1:
            data["pressure_sensor_raw"] = pressure[0]
            data["pressure_sensor_bar"] = round((pressure[0] / 1000) * 10, 2)
        else:
            data["pressure_sensor_bar"] = 0.0

        flow_status_fresh = (
            last_flow_message_time is not None
            and (time.time() - last_flow_message_time) <= FLOW_STATUS_TIMEOUT_SECONDS
        )
        if flow_status_fresh:
            flow_rate = max(0.0, latest_flow_rate_lpm)
            flow_for_model = min(flow_rate, FLOW_FOR_MAX_ESTIMATED_PRESSURE_LPM)
            target_pressure_bar = (
                flow_for_model / FLOW_FOR_MAX_ESTIMATED_PRESSURE_LPM
            ) * MAX_ESTIMATED_PRESSURE_BAR
            if flow_rate <= 0.01:
                estimated_pressure_bar = 0.0
            else:
                estimated_pressure_bar += 0.85 * (
                    target_pressure_bar - estimated_pressure_bar
                )
            data["flow_rate_lpm"] = round(flow_rate, 3)
            data["total_liters"] = round(latest_total_liters, 3)
        else:
            estimated_pressure_bar = 0.0
            data["flow_rate_lpm"] = 0.0
            data["total_liters"] = round(latest_total_liters, 3)

        data["pressure_bar"] = round(estimated_pressure_bar, 2)
        data["pressure_mpa"] = round(estimated_pressure_bar * 0.1, 4)
        data["pressure_psi"] = round(estimated_pressure_bar * 14.5038, 2)
        data["Water_Pressure_PSI"] = data["pressure_psi"]

        # Vibration gated by Motor 1
        vibration_motor_running = (
            latest_pump_motor1_state if last_pump_status_time is not None else motor1_state
        )
        if vibration_motor_running:
            data["velocity"] = round(velocity_regs[0] / 100, 2) if velocity_regs else 0.0
            data["acceleration"] = (
                round(acceleration_regs[0] / 100, 2) if acceleration_regs else 0.0
            )
        else:
            data["velocity"] = 0.0
            data["acceleration"] = 0.0

        # Turbidity 1
        turb1 = read_regs(com11, 1, 0, 4)
        if turb1:
            raw_t1 = turb1[0]
            for i in range(1, min(4, len(turb1))):
                if raw_t1 == 0:
                    raw_t1 = turb1[i]
            raw_t1 = raw_t1 / 10
            if raw_t1 < 0 or raw_t1 > 4000:
                raw_t1 = 0
            data["turbidity_tank1"] = round(raw_t1, 2)
        else:
            data["turbidity_tank1"] = 0

        # Turbidity 2
        turb2 = read_regs(com18, 1, 0, 4)
        if turb2:
            raw_t2 = turb2[0]
            for i in range(1, min(4, len(turb2))):
                if raw_t2 == 0:
                    raw_t2 = turb2[i]
            raw_t2 = raw_t2 / 10
            if raw_t2 < 0 or raw_t2 > 4000:
                raw_t2 = 0
            data["turbidity_tank2"] = round(raw_t2, 2)
        else:
            data["turbidity_tank2"] = 0

        payload = json.dumps(data)
        client.publish(TOPIC, payload, qos=1)
        print(payload)

    except Exception as e:
        print("MAIN LOOP ERROR:", e)

    time.sleep(0.2)

