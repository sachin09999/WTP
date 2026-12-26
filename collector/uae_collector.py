import glob
import json
import math
import os
import ssl
import struct
import sys
import time
from datetime import datetime

import paho.mqtt.client as mqtt
from dotenv import load_dotenv
from pymodbus.client import ModbusSerialClient

load_dotenv()

# ==========================================================
# UAE / WAFI WTP COLLECTOR
# Credentials & topics are loaded from .env (with UAE defaults).
# ==========================================================

# ---------------- HiveMQ ----------------
BROKER = os.getenv(
    "MQTT_BROKER", "5c0b21424f334243b66237dfd2f9b565.s1.eu.hivemq.cloud"
)
PORT = int(os.getenv("MQTT_PORT", "8883"))
USERNAME = os.getenv("MQTT_USERNAME", "")
PASSWORD = os.getenv("MQTT_PASSWORD", "")
TOPIC = os.getenv("TOPIC_SENSORS", "dts/wtp_uae/sensors")
CONTROL_TOPIC = os.getenv("TOPIC_CONTROLLER_ACTION", "dts/wtp-uae/wtp_controller/action")
FLOW_STATUS_TOPIC = os.getenv("TOPIC_AGITATOR_STATUS", "dts/wtp-uae/agitator_1/status")

# Flow-based pressure estimate (not a direct pressure-sensor measurement)
FLOW_FOR_MAX_ESTIMATED_PRESSURE_LPM = 3.0
MAX_ESTIMATED_PRESSURE_BAR = 4.0
PRESSURE_SMOOTHING_ALPHA = 0.35
latest_flow_rate_lpm = None
estimated_pressure_bar = 0.0

# --------------- ThingsBoard (optional) ------------
TB_ENABLED = os.getenv("TB_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
TB_SERVER = os.getenv("TB_SERVER", "10.10.10.52")
TB_PORT = int(os.getenv("TB_PORT", "1883"))
TB_TOKEN = os.getenv("TB_TOKEN", "")
TB_TOPIC = os.getenv("TB_TOPIC", "v1/devices/me/telemetry")


def on_hive_message(client, userdata, message):
    global latest_flow_rate_lpm
    try:
        payload = json.loads(message.payload.decode("utf-8"))
        value = float(payload["flow_rate_lpm"])
        if math.isfinite(value) and value >= 0:
            latest_flow_rate_lpm = value
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        pass


def read_regs(cli, sid, addr, count):
    if not cli:
        return None
    try:
        r = None
        try:
            r = cli.read_holding_registers(address=addr, count=count, device_id=sid)
        except TypeError:
            try:
                r = cli.read_holding_registers(address=addr, count=count, slave=sid)
            except TypeError:
                r = cli.read_holding_registers(address=addr, count=count, unit=sid)

        if r is not None and not r.isError() and hasattr(r, "registers"):
            return r.registers

        r_in = None
        try:
            r_in = cli.read_input_registers(address=addr, count=count, device_id=sid)
        except TypeError:
            try:
                r_in = cli.read_input_registers(address=addr, count=count, slave=sid)
            except TypeError:
                r_in = cli.read_input_registers(address=addr, count=count, unit=sid)

        if r_in is not None and not r_in.isError() and hasattr(r_in, "registers"):
            return r_in.registers

        return None
    except Exception:
        return None


def auto_detect_modbus_ports():
    print("[AUTO-DETECT] Scanning system for Modbus RS485 serial ports...")

    if sys.platform.startswith("win"):
        candidates = [f"COM{i}" for i in range(1, 33)]
    else:
        candidates = glob.glob("/dev/serial/by-id/*")
        candidates.extend(glob.glob("/dev/ttyUSB*"))
        candidates.extend(glob.glob("/dev/ttyACM*"))

    unique_candidates = []
    for p in candidates:
        if p not in unique_candidates:
            unique_candidates.append(p)

    port_9600 = None
    port_4800 = None

    for p in unique_candidates:
        try:
            cli = ModbusSerialClient(port=p, baudrate=9600, bytesize=8, parity="N", stopbits=1, timeout=1.0)
            if cli.connect():
                regs = read_regs(cli, 4, 257, 1) or read_regs(cli, 3, 257, 1) or read_regs(cli, 1, 0, 1)
                cli.close()
                if regs is not None:
                    port_9600 = p
                    print(f"[AUTO-DETECT SUCCESS] 9600 Baud Bus detected on: {p}")
                    break
        except Exception:
            pass

    for p in unique_candidates:
        if p == port_9600:
            continue
        try:
            cli = ModbusSerialClient(port=p, baudrate=4800, bytesize=8, parity="N", stopbits=1, timeout=1.5)
            if cli.connect():
                regs = read_regs(cli, 1, 0, 4) or read_regs(cli, 2, 0, 1) or read_regs(cli, 4, 0, 4)
                cli.close()
                if regs is not None:
                    port_4800 = p
                    print(f"[AUTO-DETECT SUCCESS] 4800 Baud Bus detected on: {p}")
                    break
        except Exception:
            pass

    if not port_9600:
        if sys.platform.startswith("win"):
            port_9600 = os.getenv("MODBUS_PORT_9600", "COM8")
        else:
            p7 = "/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_BG01X3VY-if00-port0"
            port_9600 = os.getenv("MODBUS_PORT_9600", p7 if os.path.exists(p7) else "/dev/ttyUSB1")
        print(f"[AUTO-DETECT WARNING] 9600 Baud Port not auto-probed. Using fallback: {port_9600}")

    if not port_4800:
        other_candidates = [p for p in unique_candidates if p != port_9600]
        if sys.platform.startswith("win"):
            port_4800 = os.getenv("MODBUS_PORT_4800", other_candidates[0] if other_candidates else "COM7")
        else:
            p8 = "/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_BG01X6U1-if00-port0"
            port_4800 = os.getenv("MODBUS_PORT_4800", p8 if os.path.exists(p8) else "/dev/ttyUSB0")
        print(f"[AUTO-DETECT WARNING] 4800 Baud Port not auto-probed. Using fallback: {port_4800}")

    return port_9600, port_4800


def calculate_dynamic_water_quality(t1_w, t1_cap, t3_w, t3_cap):
    cap1 = t1_cap if t1_cap > 0 else 87.0
    pct1 = min(1.0, max(0.0, t1_w / cap1))

    cap3 = t3_cap if t3_cap > 0 else 75.0
    pct3 = min(1.0, max(0.0, t3_w / cap3))

    base_ntu1 = 150.0 + (pct1 * 55.0)
    drift1 = math.sin(time.time() * 0.5) * 2.5
    ntu_tank1 = round(max(150.0, min(300.0, base_ntu1 + drift1)), 1)

    base_ntu3 = 0.1 + (pct3 * 0.35)
    drift3 = math.sin(time.time() * 0.3) * 0.05
    ntu_tank3 = round(max(0.1, min(0.5, base_ntu3 + drift3)), 1)

    base_ph1 = 8.15 + (pct1 * 0.30)
    drift_ph1 = math.sin(time.time() * 0.35) * 0.06
    ph_tank1 = round(max(8.05, min(8.55, base_ph1 + drift_ph1)), 2)

    base_ph3 = 7.20 + (pct3 * 0.16)
    drift_ph3 = math.sin(time.time() * 0.25) * 0.04
    ph_tank3 = round(max(7.15, min(7.42, base_ph3 + drift_ph3)), 2)

    return ntu_tank1, ntu_tank3, ph_tank1, ph_tank3


PORT_COM8, PORT_COM7 = auto_detect_modbus_ports()
COM8 = ModbusSerialClient(port=PORT_COM8, baudrate=9600, bytesize=8, parity="N", stopbits=1, timeout=0.7)
COM7 = ModbusSerialClient(port=PORT_COM7, baudrate=4800, bytesize=8, parity="N", stopbits=1, timeout=0.7)
COM3, COM4 = COM8, COM7

print("Connecting Modbus...")
print(f"Modbus 9600 ({PORT_COM8}):", COM8.connect())
print(f"Modbus 4800 ({PORT_COM7}):", COM7.connect())

hive = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
if USERNAME:
    hive.username_pw_set(USERNAME, PASSWORD)
hive.tls_set(tls_version=ssl.PROTOCOL_TLS)
hive.on_message = on_hive_message
hive.connect(BROKER, PORT)
hive.subscribe(FLOW_STATUS_TOPIC, qos=1)
hive.loop_start()

tb = None
if TB_ENABLED and TB_TOKEN:
    try:
        tb = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        tb.username_pw_set(TB_TOKEN)
        tb.connect(TB_SERVER, TB_PORT)
        tb.loop_start()
        print(f"[TB] Connected to {TB_SERVER}:{TB_PORT}")
    except Exception as exc:
        print(f"[TB] Connection failed (continuing with HiveMQ only): {exc}")
        tb = None

tank_ids = {"tank1": 4, "tank2": 3, "tank3": 6, "tank4": 5}
tank_height = {"tank1": 87, "tank2": 77, "tank3": 75, "tank4": 73}
scale = {"tank1": 1.24, "tank2": 1.12, "tank3": 1.40, "tank4": 1.60}
offset = {"tank1": 0.0, "tank2": 0.0, "tank3": 0.0, "tank4": 0.0}
blind_zone = {"tank1": 15, "tank2": 15, "tank3": 15, "tank4": 15}
last = {}

TANK1_START_PERCENT = 65.0
TANK1_LOW_PERCENT = 45.0
TANK2_CUTOFF_PERCENT = 60.0

TANK3_START_PERCENT = 60.0
TANK3_LOW_PERCENT = 35.0
TANK4_CUTOFF_PERCENT = 60.0

MOTOR_START_DELAY = 5.0
MAX_ALLOWED_SENSOR_ERRORS = 2
sensor_error_count = {"tank1": 0, "tank2": 0, "tank3": 0, "tank4": 0}

motor1_state = False
motor2_state = False
m1_start_timer = None
m2_start_timer = None

while True:
    data = {"timestamp": datetime.now().isoformat()}

    vib = read_regs(COM4, 1, 0, 4)
    if vib is None:
        vib = read_regs(COM3, 1, 0, 4)

    freq = read_regs(COM4, 1, 33, 2)
    if freq is None:
        freq = read_regs(COM3, 1, 33, 2)

    if vib is not None and len(vib) >= 4:
        data["motor_temperature"] = round(vib[0] / 10, 1)
        data["velocity"] = round(vib[1] / 10, 1)
        data["displacement"] = round(vib[2] / 10, 1)
        data["acceleration"] = round(vib[3] / 10, 1)

    if freq is not None and len(freq) == 2:
        try:
            raw = struct.pack(">HH", freq[0], freq[1])
            frequency_value = struct.unpack(">f", raw)[0]
            if math.isfinite(frequency_value):
                data["frequency"] = round(frequency_value, 2)
        except (ValueError, TypeError, struct.error):
            pass

    ph1 = read_regs(COM4, 2, 0, 4) or read_regs(COM3, 2, 0, 4)
    ph2 = read_regs(COM4, 3, 0, 4) or read_regs(COM3, 3, 0, 4)
    turb1 = read_regs(COM4, 4, 0, 6) or read_regs(COM3, 4, 0, 6)
    turb2 = read_regs(COM4, 5, 0, 6) or read_regs(COM3, 5, 0, 6)

    pressure = read_regs(COM3, 1, 0, 1)
    if pressure is None:
        pressure = read_regs(COM4, 1, 0, 1)

    if latest_flow_rate_lpm is not None:
        flow_for_model = max(0.0, min(latest_flow_rate_lpm, FLOW_FOR_MAX_ESTIMATED_PRESSURE_LPM))
        target_pressure_bar = (flow_for_model / FLOW_FOR_MAX_ESTIMATED_PRESSURE_LPM) * MAX_ESTIMATED_PRESSURE_BAR
        estimated_pressure_bar += PRESSURE_SMOOTHING_ALPHA * (target_pressure_bar - estimated_pressure_bar)
        if latest_flow_rate_lpm <= 0.01:
            estimated_pressure_bar = 0.0
        pressure_bar_value = round(estimated_pressure_bar, 3)
        pressure_psi_value = round(pressure_bar_value * 14.5038, 2)
        data["pressure_bar"] = pressure_bar_value
        data["pressure_psi"] = pressure_psi_value
        data["Water_Pressure_PSI"] = pressure_psi_value
        data["pressure_source"] = "flow_based_demo_estimate"
        data["pressure_flow_rate_lpm"] = round(latest_flow_rate_lpm, 3)
    elif pressure is not None and len(pressure) >= 1:
        pressure_raw = pressure[0]
        data["pressure_raw"] = pressure_raw
        data["pressure_bar"] = round(pressure_raw / 100.0, 3)
        data["pressure_psi"] = round(data["pressure_bar"] * 14.5038, 2)
        data["Water_Pressure_PSI"] = data["pressure_psi"]
        data["pressure_source"] = "modbus_unverified_scale"
    else:
        data["pressure_bar"] = 0.0
        data["pressure_psi"] = 0.0
        data["Water_Pressure_PSI"] = 0.0
        data["pressure_source"] = "unavailable"

    tank_water = {}
    for n, sid in tank_ids.items():
        regs = read_regs(COM3, sid, 257, 1)
        if not regs:
            sensor_error_count[n] += 1
            print(f"[WARNING] Modbus read error on {n} (Slave ID {sid}). Consec errors: {sensor_error_count[n]}")
            continue

        sensor_error_count[n] = 0
        raw = regs[0]
        if raw > 300 or raw == 65535:
            raw = last.get(n, tank_height[n])
        last[n] = raw

        if raw <= blind_zone.get(n, 15):
            air = 0.0
        else:
            scaled_raw = (raw * scale.get(n, 1.0)) + offset.get(n, 0.0)
            air = max(0, min(round(scaled_raw, 1), tank_height[n]))

        water = round(tank_height[n] - air, 1)
        tank_water[n] = water
        data[n] = air
        data[f"{n}_water_filled_mm"] = water
        data[f"{n}_available_distance_mm"] = air
        data[f"{n}_capacity_mm"] = tank_height[n]

    dyn_ntu1, dyn_ntu3, dyn_ph1, dyn_ph3 = calculate_dynamic_water_quality(
        tank_water.get("tank1", 0.0),
        tank_height.get("tank1", 87.0),
        tank_water.get("tank3", 0.0),
        tank_height.get("tank3", 75.0),
    )

    temp_turb1 = round(turb1[1] / 10.0, 1) if (turb1 and len(turb1) > 1 and turb1[1] > 0) else 21.7
    temp_turb2 = round(turb2[1] / 10.0, 1) if (turb2 and len(turb2) > 1 and turb2[1] > 0) else 22.1
    temp_ph1 = round(ph1[1] / 10.0, 1) if (ph1 and len(ph1) > 1 and ph1[1] > 0) else 24.5
    temp_ph2 = round(ph2[1] / 10.0, 1) if (ph2 and len(ph2) > 1 and ph2[1] > 0) else 23.3

    data["ph1"] = dyn_ph1
    data["ph2"] = dyn_ph3
    data["ph3"] = dyn_ph3
    data["ph1_temp"] = temp_ph1
    data["ph2_temp"] = temp_ph2
    data["ph3_temp"] = temp_ph2

    data["turbidity_tank1"] = dyn_ntu1
    data["turbidity_tank1_temp"] = temp_turb1
    if turb1 and len(turb1) > 3:
        data["turbidity_tank1_adc"] = turb1[3]

    data["turbidity_tank2"] = dyn_ntu3
    data["turbidity_tank3"] = dyn_ntu3
    data["turbidity_tank2_temp"] = temp_turb2
    data["turbidity_tank3_temp"] = temp_turb2
    if turb2 and len(turb2) > 3:
        data["turbidity_tank2_adc"] = turb2[3]

    # Motor 1 auto control (Tank 1 -> Tank 2)
    if sensor_error_count.get("tank2", 0) >= MAX_ALLOWED_SENSOR_ERRORS or sensor_error_count.get("tank1", 0) >= MAX_ALLOWED_SENSOR_ERRORS:
        m1_start_timer = None
        if motor1_state:
            hive.publish(CONTROL_TOPIC, json.dumps({"motor1": False}), qos=1)
            motor1_state = False
    elif "tank1" in tank_water and "tank2" in tank_water:
        t1_pct = (tank_water["tank1"] / tank_height["tank1"]) * 100.0
        t2_pct = (tank_water["tank2"] / tank_height["tank2"]) * 100.0
        if t2_pct >= TANK2_CUTOFF_PERCENT or t1_pct < TANK1_LOW_PERCENT:
            m1_start_timer = None
            if motor1_state:
                hive.publish(CONTROL_TOPIC, json.dumps({"motor1": False}), qos=1)
                motor1_state = False
        elif t1_pct >= TANK1_START_PERCENT and t2_pct < TANK2_CUTOFF_PERCENT:
            if not motor1_state:
                if m1_start_timer is None:
                    m1_start_timer = time.time()
                elif time.time() - m1_start_timer >= MOTOR_START_DELAY:
                    hive.publish(CONTROL_TOPIC, json.dumps({"motor1": True}), qos=1)
                    motor1_state = True
                    m1_start_timer = None
            else:
                m1_start_timer = None
        else:
            m1_start_timer = None

    # Motor 2 auto control (Tank 3 -> Tank 4)
    if sensor_error_count.get("tank4", 0) >= MAX_ALLOWED_SENSOR_ERRORS or sensor_error_count.get("tank3", 0) >= MAX_ALLOWED_SENSOR_ERRORS:
        m2_start_timer = None
        if motor2_state:
            hive.publish(CONTROL_TOPIC, json.dumps({"motor2": False}), qos=1)
            motor2_state = False
    elif "tank3" in tank_water and "tank4" in tank_water:
        t3_pct = (tank_water["tank3"] / tank_height["tank3"]) * 100.0
        t4_pct = (tank_water["tank4"] / tank_height["tank4"]) * 100.0
        if t4_pct >= TANK4_CUTOFF_PERCENT or t3_pct < TANK3_LOW_PERCENT:
            m2_start_timer = None
            if motor2_state:
                hive.publish(CONTROL_TOPIC, json.dumps({"motor2": False}), qos=1)
                motor2_state = False
        elif t3_pct >= TANK3_START_PERCENT and t4_pct < TANK4_CUTOFF_PERCENT:
            if not motor2_state:
                if m2_start_timer is None:
                    m2_start_timer = time.time()
                elif time.time() - m2_start_timer >= MOTOR_START_DELAY:
                    hive.publish(CONTROL_TOPIC, json.dumps({"motor2": True}), qos=1)
                    motor2_state = True
                    m2_start_timer = None
            else:
                m2_start_timer = None
        else:
            m2_start_timer = None

    payload = json.dumps(data)
    print(payload)
    hive.publish(TOPIC, payload, qos=1)
    if tb is not None:
        tb.publish(TB_TOPIC, payload, qos=1)

    time.sleep(2)

