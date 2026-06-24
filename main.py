import network
import urequests
import time
import os
import json
import ujson

from machine import Pin, SPI, ADC
from st7735 import TFT, TFTColor
from sysfont import terminalfont as sysfont
from umqtt.simple import MQTTClient

# ─────────────────────────────
# CONFIG
# ─────────────────────────────

CONFIG_FILE = "config.json"

def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return json.load(f)
    except Exception as e:
        print("Config load error:", e)
        return {}

config = load_config()

SSID = config.get("wifi_ssid", "")
PASSWORD = config.get("wifi_password", "")

MQTT_BROKER = config.get("mqtt_broker", "192.168.178.25")
DEVICE_ID = config.get("device_id", "garden01")

TOPIC_BASE = "garden/" + DEVICE_ID

# ─────────────────────────────
# WIFI
# ─────────────────────────────

def connect_wifi():
    if not SSID:
        print("No WiFi SSID configured")
        return False

    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    wlan.connect(SSID, PASSWORD)

    print("Connecting WiFi", end="")
    for _ in range(20):
        if wlan.isconnected():
            break
        print(".", end="")
        time.sleep(0.5)

    if wlan.isconnected():
        print("\nWiFi OK:", wlan.ifconfig()[0])
        return True

    print("\nWiFi FAILED")
    return False

# ─────────────────────────────
# MQTT
# ─────────────────────────────

client = MQTTClient(DEVICE_ID, MQTT_BROKER)

def mqtt_connect():
    try:
        client.connect()
        print("MQTT connected")
        time.sleep(1)
        return True
    except Exception as e:
        print("MQTT connect error:", e)
        return False

def mqtt_publish(temp, humidity, wind, moisture, watering):
    payload = ujson.dumps({
        "temp": temp,
        "humidity": humidity,
        "wind": wind,
        "moisture": moisture,
        "watering": watering
    })

    try:
        client.publish(TOPIC_BASE + "/telemetry", payload)
    except Exception as e:
        print("MQTT publish failed:", e)

        # hard reconnect
        try:
            print("Reconnecting MQTT...")
            client.connect()
            client.publish(TOPIC_BASE + "/telemetry", payload)
            print("MQTT reconnected")
        except Exception as e2:
            print("MQTT reconnect failed:", e2)

# ─────────────────────────────
# DISPLAY
# ─────────────────────────────

spi = SPI(1, baudrate=8000000, polarity=0, phase=0,
          sck=Pin(4), mosi=Pin(6))

tft = TFT(spi, aDC=2, aReset=3, aCS=7)
tft.initr()
tft.rgb(True)
tft.fill(TFT.BLACK)

def draw_dashboard(temp, humidity, wind, moisture, watering):
    tft.fill(TFT.BLACK)

    tft.text((0, 0), "=== SMART GARDEN ===", TFT.CYAN, sysfont, 1)

    tft.text((0, 20), "Temp:  {} C".format(temp), TFT.WHITE, sysfont, 1)
    tft.text((0, 35), "Hum:   {} %".format(humidity), TFT.WHITE, sysfont, 1)
    tft.text((0, 50), "Wind:  {} km/h".format(wind), TFT.WHITE, sysfont, 1)

    tft.text((0, 70), "Soil:  {} %".format(moisture), TFT.GREEN, sysfont, 1)

    if watering:
        tft.text((0, 100), ">> WATERING <<", TFT.RED, sysfont, 1)
    else:
        tft.text((0, 100), "Pump idle", TFT.GRAY, sysfont, 1)

# ─────────────────────────────
# MOISTURE SENSOR
# ─────────────────────────────

moisture_pin = ADC(Pin(0))
moisture_pin.atten(ADC.ATTN_11DB)

def read_moisture():
    raw = moisture_pin.read()
    return 100 - int((raw / 4095) * 100)

# ─────────────────────────────
# PUMP
# ─────────────────────────────

pump = Pin(1, Pin.OUT)
pump.value(0)

def run_pump_cycle():
    print("Pump ON")
    pump.value(1)
    time.sleep(10)

    print("Pump OFF")
    pump.value(0)
    time.sleep(5)

    print("Pump ON again")
    pump.value(1)
    time.sleep(10)

    pump.value(0)
    print("Pump done")

# ─────────────────────────────
# WEATHER
# ─────────────────────────────

WEATHER_URL = (
    "http://api.open-meteo.com/v1/forecast"
    "?latitude=47.3333&longitude=17.4667"
    "&current=temperature_2m,relative_humidity_2m,wind_speed_10m"
)

def fetch_weather():
    try:
        r = urequests.get(WEATHER_URL, timeout=10)
        d = r.json()["current"]
        r.close()

        return (
            d["temperature_2m"],
            d["relative_humidity_2m"],
            d["wind_speed_10m"]
        )

    except Exception as e:
        print("Weather error:", e)
        return "--", "--", "--"

# ─────────────────────────────
# INIT
# ─────────────────────────────

connect_wifi()
mqtt_connect()

temp, humidity, wind = fetch_weather()
last_weather = time.ticks_ms()

# ─────────────────────────────
# MAIN LOOP
# ─────────────────────────────

while True:

    # refresh weather every 10 min
    if time.ticks_diff(time.ticks_ms(), last_weather) > 600000:
        temp, humidity, wind = fetch_weather()
        last_weather = time.ticks_ms()

    moisture = read_moisture()
    watering = moisture < 30

    print("Soil:{} Temp:{} Wind:{}".format(moisture, temp, wind))

    draw_dashboard(temp, humidity, wind, moisture, watering)

    mqtt_publish(temp, humidity, wind, moisture, watering)

    if watering:
        run_pump_cycle()

    time.sleep(5)