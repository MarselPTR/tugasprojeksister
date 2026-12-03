"""Komponen 1: MQTT broker (TCP). Memakai amqtt (broker MQTT murni Python)."""
import argparse
import asyncio
import logging
import os
import signal

from amqtt.broker import Broker

import config
from common import install_stop


async def main(log_path: str):
    logging.basicConfig(level=logging.INFO, filename=log_path,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = {
        "listeners": {"default": {"type": "tcp", "bind": f"{config.MQTT_BIND}:{config.MQTT_PORT}",
                                  "max_connections": 0}},
        "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}},
    }
    broker = Broker(cfg)
    await broker.start()
    print(f"[broker] MQTT broker aktif di {config.MQTT_BIND}:{config.MQTT_PORT}/tcp", flush=True)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    install_stop(stop, loop)
    await stop.wait()
    await broker.shutdown()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=os.path.join("logs", "broker.log"))
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.log), exist_ok=True)
    asyncio.run(main(a.log))
