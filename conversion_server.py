"""Komponen 3: Conversion server. Dua modul dalam satu program:

  m2c  MQTT subscriber  -> CoAP POST client      (MQTT ke CoAP)
  c2m  CoAP GET client (polling) -> MQTT publisher (CoAP ke MQTT)

Fitur yang dinilai: validasi struktur pesan, ID asli dipertahankan, deduplikasi
(last_id + himpunan ID), pencegahan loop (origin + hops), penanganan error, log
terstruktur, dan sampling CPU/memori proses ini dengan psutil.
"""
import argparse
import asyncio
import json
import os
import signal
import threading
import time

import aiocoap
import paho.mqtt.client as mqtt
import psutil
from aiocoap import Code, Message

import config
from common import EventLog, install_stop, now, sha, touch, validate_message


# ------------------------------------------------------------------ sampling CPU/memori
def start_cpu_sampler(path: str, stop: threading.Event):
    """Sampling proses conversion server tiap CPU_SAMPLE_INTERVAL detik.
    cpu_percent diukur terhadap SATU core (nilai 100 = satu core penuh)."""
    proc = psutil.Process()
    proc.cpu_percent(None)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    f = open(path, "w", buffering=1)
    f.write("ts,cpu_percent,rss_mb,threads\n")

    def loop():
        while not stop.wait(config.CPU_SAMPLE_INTERVAL):
            f.write(f"{now():.3f},{proc.cpu_percent(None):.2f},{proc.memory_info().rss/1e6:.2f},{proc.num_threads()}\n")
        f.close()

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return t


# ------------------------------------------------------------------ modul MQTT -> CoAP
async def run_m2c(log: EventLog, stop: asyncio.Event, ready_flag: asyncio.Event):
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    d = config.DIRECTIONS["m2c"]
    ctx = await aiocoap.Context.create_client_context()
    uri = f"coap://{config.COAP_HOST}:{config.COAP_PORT}/{d['resource']}"

    def on_connect(c, ud, flags, rc, props=None):
        c.subscribe(d["topic"], qos=config.MQTT_QOS)

    def on_subscribe(c, ud, mid, rcs, props=None):
        loop.call_soon_threadsafe(ready_flag.set)

    def on_message(c, ud, msg):  # thread paho: catat receive_ts SEGERA, lalu antre
        loop.call_soon_threadsafe(q.put_nowait, (now(), msg.topic, msg.payload))

    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="conv-m2c-sub")
    cli.on_connect, cli.on_subscribe, cli.on_message = on_connect, on_subscribe, on_message
    cli.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
    cli.loop_start()

    seen = set()
    while not stop.is_set():
        try:
            recv_ts, topic, raw = await asyncio.wait_for(q.get(), timeout=0.5)
        except asyncio.TimeoutError:
            continue
        # tahap 3: pisahkan topic dan payload, validasi struktur
        try:
            m = json.loads(raw)
            ok, why = validate_message(m)
        except Exception as e:
            ok, why, m = False, f"json: {e}", None
        mid = m.get("id", "") if isinstance(m, dict) else ""
        log.write("received", mid, extra={"topic": topic, "valid": ok, "why": why, "queue": q.qsize()}, ts=recv_ts)
        if not ok:
            log.write("drop_invalid", mid, extra=why)
            continue
        # pencegah loop + deduplikasi
        if m["origin"] != "mqtt" or m["hops"] >= 1:
            log.write("drop_loop", mid, extra={"origin": m["origin"], "hops": m["hops"]})
            continue
        if mid in seen:
            log.write("drop_duplicate", mid)
            continue
        seen.add(mid)
        # tahap 4: bentuk CoAP POST, ID dan payload dipertahankan
        m["hops"] += 1
        body = json.dumps(m, separators=(",", ":")).encode()
        start_ts = now()
        log.write("convert_start", mid, sha(m["payload"]), ts=start_ts)
        try:
            r = await asyncio.wait_for(ctx.request(Message(code=Code.POST, uri=uri, payload=body)).response, timeout=30)
            end_ts = now()
            log.write("convert_end", mid, sha(m["payload"]), extra={"code": str(r.code)}, ts=end_ts)
        except Exception as e:
            log.write("convert_error", mid, extra=repr(e))
    cli.loop_stop()
    cli.disconnect()
    await ctx.shutdown()


# ------------------------------------------------------------------ modul CoAP -> MQTT
async def run_c2m(log: EventLog, stop: asyncio.Event, ready_flag: asyncio.Event, interval: float):
    d = config.DIRECTIONS["c2m"]
    ctx = await aiocoap.Context.create_client_context()
    uri = f"coap://{config.COAP_HOST}:{config.COAP_PORT}/{d['resource']}"
    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="conv-c2m-pub")
    cli.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
    cli.loop_start()
    ready_flag.set()

    last_id, seen = None, set()
    loop = asyncio.get_running_loop()
    next_tick = loop.time()
    while not stop.is_set():
        poll_ts = now()
        try:
            r = await asyncio.wait_for(ctx.request(Message(code=Code.GET, uri=uri)).response, timeout=10)
            recv_ts = now()
            if r.code != Code.CONTENT:
                log.write("poll", extra={"result": str(r.code)}, ts=poll_ts)
            else:
                try:
                    m = json.loads(r.payload)
                    ok, why = validate_message(m)
                except Exception as e:
                    ok, why, m = False, f"json: {e}", None
                mid = m.get("id", "") if isinstance(m, dict) else ""
                log.write("poll", mid, extra={"result": "content", "valid": ok}, ts=poll_ts)
                log.write("received", mid, extra={"valid": ok, "why": why}, ts=recv_ts)
                if not ok:
                    log.write("drop_invalid", mid, extra=why)
                elif m["origin"] != "coap" or m["hops"] >= 1:
                    log.write("drop_loop", mid, extra={"origin": m["origin"], "hops": m["hops"]})
                elif mid == last_id or mid in seen:
                    log.write("skip", mid, extra="sudah diproses (last_id/seen)")
                else:
                    last_id = mid
                    seen.add(mid)
                    m["hops"] += 1
                    start_ts = recv_ts
                    log.write("convert_start", mid, sha(m["payload"]), ts=start_ts)
                    info = cli.publish(d["topic"], json.dumps(m, separators=(",", ":")), qos=config.MQTT_QOS)
                    info.wait_for_publish(timeout=30)
                    end_ts = now()
                    log.write("convert_end", mid, sha(m["payload"]), extra={"mqtt_rc": info.rc}, ts=end_ts)
        except Exception as e:
            log.write("poll_error", extra=repr(e), ts=poll_ts)
        next_tick += interval
        wait = next_tick - loop.time()
        if wait < 0:                # terlambat: lompati tick yang terlewat
            next_tick = loop.time()
            wait = 0
        try:
            await asyncio.wait_for(stop.wait(), timeout=wait)
        except asyncio.TimeoutError:
            pass
    cli.loop_stop()
    cli.disconnect()
    await ctx.shutdown()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--direction", choices=["m2c", "c2m", "both"], default="both")
    ap.add_argument("--log", required=True)
    ap.add_argument("--cpu-log", default=os.path.join("logs", "cpu.csv"))
    ap.add_argument("--ready", default=None)
    ap.add_argument("--poll-interval", type=float, default=config.POLL_INTERVAL)
    a = ap.parse_args()

    log = EventLog(a.log)
    stop_t = threading.Event()
    start_cpu_sampler(a.cpu_log, stop_t)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    install_stop(stop, loop)

    tasks, flags = [], []
    if a.direction in ("m2c", "both"):
        f = asyncio.Event(); flags.append(f)
        tasks.append(asyncio.create_task(run_m2c(log, stop, f)))
    if a.direction in ("c2m", "both"):
        f = asyncio.Event(); flags.append(f)
        tasks.append(asyncio.create_task(run_c2m(log, stop, f, a.poll_interval)))
    for f in flags:
        await f.wait()
    log.write("ready", extra={"direction": a.direction, "pid": os.getpid()})
    print(f"[conversion_server] siap arah={a.direction} pid={os.getpid()}", flush=True)
    if a.ready:
        touch(a.ready)
    await stop.wait()
    await asyncio.gather(*tasks, return_exceptions=True)
    stop_t.set()
    log.close()


if __name__ == "__main__":
    asyncio.run(main())
