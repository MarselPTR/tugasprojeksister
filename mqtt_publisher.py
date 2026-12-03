"""Komponen 4: MQTT publisher (sumber arah MQTT -> CoAP). Membuat pesan uji ber-ID,
ber-timestamp, lalu publish ke topik pada broker dengan laju tetap."""
import argparse
import json
import os
import time

import paho.mqtt.client as mqtt

import config
from common import EventLog, build_message, make_base_payload, now, sha


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, help="awalan ID pesan, mis. m2c-matrix-r01")
    ap.add_argument("--rate", type=float, required=True, help="pesan per detik")
    ap.add_argument("--count", type=int, required=True, help="jumlah pesan")
    ap.add_argument("--payload-bytes", type=int, default=config.DEFAULT_PAYLOAD_BYTES)
    ap.add_argument("--topic", default=config.DIRECTIONS["m2c"]["topic"])
    ap.add_argument("--log", required=True)
    a = ap.parse_args()

    log = EventLog(a.log)
    base = make_base_payload(a.payload_bytes)
    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"pub-{a.tag}")
    for attempt in range(20):               # broker bisa terlambat siap (mis. di Windows)
        try:
            cli.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
            break
        except OSError:
            time.sleep(0.5)
    else:
        raise SystemExit("tidak bisa terhubung ke broker MQTT")
    cli.loop_start()
    log.write("start", extra={"rate": a.rate, "count": a.count, "payload_bytes": a.payload_bytes})
    t0 = time.monotonic() + 0.2
    last = None
    for i in range(a.count):
        delay = t0 + i / a.rate - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        m = build_message(a.tag, i, "mqtt_publisher", "mqtt", base)
        m["sent_ts"] = now()
        raw = json.dumps(m, separators=(",", ":"))
        log.write("sent", m["id"], sha(m["payload"]), ts=m["sent_ts"])
        last = cli.publish(a.topic, raw, qos=config.MQTT_QOS)
    if last is not None:
        last.wait_for_publish(timeout=30)
    log.write("end")
    cli.loop_stop()
    cli.disconnect()
    log.close()


if __name__ == "__main__":
    main()
