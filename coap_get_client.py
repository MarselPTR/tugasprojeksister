"""Komponen 6b: CoAP GET client (verifikator arah MQTT -> CoAP). Membaca resource tujuan
secara berkala dan mencatat ID serta hash payload; analisis membandingkannya dengan
pesan MQTT awal sebagai bukti integritas ujung ke ujung."""
import argparse
import asyncio
import json
import signal

import aiocoap
from aiocoap import Code, Message

import config
from common import EventLog, install_stop, now, sha, touch


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--resource", default=config.DIRECTIONS["m2c"]["resource"])
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--log", required=True)
    ap.add_argument("--ready", default=None)
    a = ap.parse_args()
    log = EventLog(a.log)
    ctx = await aiocoap.Context.create_client_context()
    uri = f"coap://{config.COAP_HOST}:{config.COAP_PORT}/{a.resource}"
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    install_stop(stop, loop)
    if a.ready:
        touch(a.ready)
    last = None
    while not stop.is_set():
        ts = now()
        try:
            r = await asyncio.wait_for(ctx.request(Message(code=Code.GET, uri=uri)).response, timeout=10)
            if r.code == Code.CONTENT:
                m = json.loads(r.payload)
                log.write("get", m["id"], sha(m["payload"]), extra={"new": m["id"] != last}, ts=now())
                last = m["id"]
        except Exception as e:
            log.write("get_error", extra=repr(e), ts=ts)
        try:
            await asyncio.wait_for(stop.wait(), timeout=a.interval)
        except asyncio.TimeoutError:
            pass
    log.close()
    await ctx.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
