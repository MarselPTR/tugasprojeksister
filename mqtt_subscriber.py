"""Komponen 5: MQTT subscriber (tujuan arah CoAP -> MQTT). Menerima hasil translasi dan
mencatat ID serta hash payload untuk verifikasi integritas."""
import argparse
import json
import signal
import threading

import paho.mqtt.client as mqtt

import config
from common import EventLog, install_stop, now, sha, touch


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default=config.DIRECTIONS["c2m"]["topic"])
    ap.add_argument("--log", required=True)
    ap.add_argument("--ready", default=None, help="berkas penanda siap")
    a = ap.parse_args()
    log = EventLog(a.log)
    stop = threading.Event()

    def on_connect(c, ud, flags, rc, props=None):
        c.subscribe(a.topic, qos=config.MQTT_QOS)

    def on_subscribe(c, ud, mid, rcs, props=None):
        if a.ready:
            touch(a.ready)

    def on_message(c, ud, msg):
        ts = now()
        try:
            m = json.loads(msg.payload)
            log.write("received", m["id"], sha(m["payload"]), extra={"topic": msg.topic, "hops": m.get("hops")}, ts=ts)
        except Exception as e:
            log.write("invalid", extra=str(e), ts=ts)

    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sub-{a.topic}")
    cli.on_connect, cli.on_subscribe, cli.on_message = on_connect, on_subscribe, on_message
    cli.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
    cli.loop_start()
    install_stop(stop)
    stop.wait()
    cli.loop_stop()
    cli.disconnect()
    log.close()


if __name__ == "__main__":
    main()
