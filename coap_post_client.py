"""Komponen 6a: CoAP POST client (sumber arah CoAP -> MQTT). Mengirim pesan ber-ID unik
ke resource sumber pada CoAP server dengan laju tetap."""
import argparse
import asyncio
import json
import time

import aiocoap
from aiocoap import Code, Message

import config
from common import EventLog, build_message, make_base_payload, now, sha


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--rate", type=float, required=True, help="pesan per detik")
    ap.add_argument("--count", type=int, required=True)
    ap.add_argument("--payload-bytes", type=int, default=config.DEFAULT_PAYLOAD_BYTES)
    ap.add_argument("--resource", default=config.DIRECTIONS["c2m"]["resource"])
    ap.add_argument("--log", required=True)
    a = ap.parse_args()

    log = EventLog(a.log)
    base = make_base_payload(a.payload_bytes)
    ctx = await aiocoap.Context.create_client_context()
    uri = f"coap://{config.COAP_HOST}:{config.COAP_PORT}/{a.resource}"
    log.write("start", extra={"rate": a.rate, "count": a.count, "payload_bytes": a.payload_bytes})

    async def post(m, raw):
        t = time.monotonic()
        try:
            r = await ctx.request(Message(code=Code.POST, uri=uri, payload=raw)).response
            log.write("ack", m["id"], extra={"code": str(r.code), "rtt": round(time.monotonic() - t, 6)})
        except Exception as e:
            log.write("post_error", m["id"], extra=repr(e))

    tasks = []
    loop = asyncio.get_running_loop()
    t0 = loop.time() + 0.2
    for i in range(a.count):
        d = t0 + i / a.rate - loop.time()
        if d > 0:
            await asyncio.sleep(d)
        m = build_message(a.tag, i, "coap_post_client", "coap", base)
        m["sent_ts"] = now()
        raw = json.dumps(m, separators=(",", ":")).encode()
        log.write("sent", m["id"], sha(m["payload"]), ts=m["sent_ts"])
        tasks.append(asyncio.create_task(post(m, raw)))
    await asyncio.gather(*tasks)
    log.write("end")
    log.close()
    await ctx.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
