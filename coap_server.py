"""Komponen 2: CoAP server (UDP). Menyediakan resource POST dan GET, menyimpan data TERBARU."""
import argparse
import asyncio
import json
import os
import signal

import aiocoap
import aiocoap.resource as resource
from aiocoap import Code

import config
from common import EventLog, install_stop, now, sha


class LatestResource(resource.Resource):
    """POST: simpan pesan (menimpa yang lama). GET: kembalikan pesan terbaru."""

    def __init__(self, name: str, log: EventLog):
        super().__init__()
        self.name, self.log, self.latest = name, log, None

    async def render_post(self, request):
        ts = now()
        raw = request.payload.decode("utf-8", errors="replace")
        try:
            m = json.loads(raw)
            mid, digest = m["id"], sha(m["payload"])
        except Exception as e:  # struktur salah -> 4.00 Bad Request
            self.log.write("post_rejected", extra=f"{self.name}:{e}", ts=ts)
            return aiocoap.Message(code=Code.BAD_REQUEST)
        self.latest = raw
        self.log.write("stored", mid, digest, extra=self.name, ts=ts)
        return aiocoap.Message(code=Code.CHANGED)

    async def render_delete(self, request):
        """Dipakai skrip eksperimen untuk mengosongkan resource sebelum tiap pengulangan."""
        self.latest = None
        self.log.write("reset", extra=self.name)
        return aiocoap.Message(code=Code.DELETED)

    async def render_get(self, request):
        if self.latest is None:
            return aiocoap.Message(code=Code.NOT_FOUND)
        return aiocoap.Message(code=Code.CONTENT, payload=self.latest.encode("utf-8"))


async def main(log_path: str):
    log = EventLog(log_path, append=True)
    site = resource.Site()
    for d in config.DIRECTIONS.values():
        site.add_resource([d["resource"]], LatestResource(d["resource"], log))
    await aiocoap.Context.create_server_context(site, bind=(config.COAP_BIND, config.COAP_PORT))
    print(f"[coap_server] aktif di {config.COAP_BIND}:{config.COAP_PORT}/udp "
          f"resource: {[d['resource'] for d in config.DIRECTIONS.values()]}", flush=True)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    install_stop(stop, loop)
    await stop.wait()
    log.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=os.path.join("logs", "coap_server.csv"))
    a = ap.parse_args()
    asyncio.run(main(a.log))
