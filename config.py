"""Konfigurasi bersama seluruh komponen replikasi MQTT <-> CoAP.

Semua komponen berbicara lewat jaringan IP biasa (TCP untuk MQTT, UDP untuk CoAP).
Ganti alamat di sini (atau lewat environment variable) jika komponen dijalankan
pada VM / container / host LAN yang berbeda.
"""
import os
import socket


def _ensure_coap_transport():
    """aiocoap secara default memakai transport udp6 (butuh IPv6). Jika IPv6 tidak tersedia
    (mis. sebagian container/VM), pakai transport IPv4: server 'simplesocketserver' dan
    client 'simple6'. Pada mesin normal (IPv6 aktif) tidak ada yang diubah."""
    try:
        s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        s.close()
    except OSError:
        os.environ.setdefault("AIOCOAP_SERVER_TRANSPORT", "simplesocketserver")
        os.environ.setdefault("AIOCOAP_CLIENT_TRANSPORT", "simple6")


_ensure_coap_transport()

# --- kompatibilitas Windows -----------------------------------------------------
# aiocoap + asyncio di Windows butuh SelectorEventLoop dan transport UDP "sederhana".
if os.name == "nt":
    import asyncio
    os.environ["AIOCOAP_SERVER_TRANSPORT"] = "simplesocketserver"
    os.environ["AIOCOAP_CLIENT_TRANSPORT"] = "simple6"
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    except AttributeError:
        pass

# --- alamat dan port (terdokumentasi, lihat README) -----------------------------
MQTT_HOST = os.environ.get("MQTT_HOST", "127.0.0.1")   # MQTT broker (TCP)
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
COAP_HOST = os.environ.get("COAP_HOST", "127.0.0.1")   # CoAP server (UDP)
COAP_PORT = int(os.environ.get("COAP_PORT", "5683"))
COAP_BIND = os.environ.get("COAP_BIND", "0.0.0.0" if COAP_HOST != "127.0.0.1" else "127.0.0.1")
MQTT_BIND = os.environ.get("MQTT_BIND", "0.0.0.0" if MQTT_HOST != "127.0.0.1" else "127.0.0.1")

# --- nama topik MQTT dan resource CoAP per arah ---------------------------------
# Arah m2c (MQTT -> CoAP): publisher -> topik -> conversion -> POST ke resource
# Arah c2m (CoAP -> MQTT): POST client -> resource -> conversion (GET) -> topik
DIRECTIONS = {
    "m2c": {"topic": "sister/m2c", "resource": "m2c"},
    "c2m": {"topic": "sister/c2m", "resource": "c2m"},
}

# --- parameter perilaku ----------------------------------------------------------
POLL_INTERVAL = float(os.environ.get("POLL_INTERVAL", "1.0"))  # detik, CoAP GET conversion (soal: 1 detik)
DEFAULT_PAYLOAD_BYTES = int(os.environ.get("PAYLOAD_BYTES", "1024"))  # lihat README bagian payload
MQTT_QOS = 1
CPU_SAMPLE_INTERVAL = 1.0  # detik, sampling psutil
