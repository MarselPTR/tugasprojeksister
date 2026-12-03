"""Orkestrator eksperimen otomatis.

Menjalankan broker + CoAP server (kecuali --external-servers), lalu skenario:
  matrix  : matriks 4.1. Pengulangan ke-k memakai laju (k * step) pesan/menit selama
            --minutes menit, untuk kedua arah (R1: m2c, R2: c2m).
  rate10 / rate20 : 10 dan 20 pesan/detik, --rate-count pesan (artikel: 200), --rate-reps ulangan.
Setiap komponen berjalan sebagai proses terpisah dan menulis log CSV sendiri.

Contoh:
  python run_experiment.py --out results/final                 # eksperimen penuh (+-105 menit)
  python run_experiment.py --out results/uji --minutes 0.5 --matrix-reps 3 --rate-reps 1
"""
import argparse
import asyncio
import json
import os
import platform
import signal
import subprocess
import tempfile
import uuid
import sys
import threading
import time

import aiocoap
from aiocoap import Code, Message

import config
from common import USE_STOPFILE, stop_file, touch

os.environ.setdefault("PYTHONUTF8", "1")   # keluaran proses anak selalu UTF-8 (penting di Windows)
PY = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))


def script(name):
    return os.path.join(HERE, name)


def wait_files(paths, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if all(os.path.exists(p) for p in paths):
            return True
        time.sleep(0.1)
    raise TimeoutError(f"komponen tidak siap: {paths}")


def spawn(cmd, **kw):
    """Popen dengan jalur berkas-penanda unik. Di Windows, python.exe milik venv adalah peluncur yang
    memunculkan proses Python sebenarnya ber-PID lain, sehingga berkas bernama PID-peluncur tidak akan
    pernah terlihat oleh proses yang dituju (dan tertinggal sebagai berkas basi)."""
    path = os.path.join(tempfile.gettempdir(), f"sister_stop_{uuid.uuid4().hex}")
    p = subprocess.Popen(cmd, env=dict(os.environ, SISTER_STOP_PATH=path), **kw)
    p.stop_path = path
    return p


def cleanup_stop(p):
    try:
        os.remove(getattr(p, "stop_path", None) or stop_file(p.pid))
    except (OSError, TypeError):
        pass


def stop_proc(p, grace=10):
    if p.poll() is None:
        if USE_STOPFILE:                 # Windows: berkas penanda (lihat common.install_stop)
            touch(getattr(p, "stop_path", None) or stop_file(p.pid))
        else:
            p.send_signal(signal.SIGTERM)
        try:
            p.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            p.kill()


def coap_reset(resource):
    async def go():
        ctx = await aiocoap.Context.create_client_context()
        try:
            await asyncio.wait_for(ctx.request(Message(
                code=Code.DELETE, uri=f"coap://{config.COAP_HOST}:{config.COAP_PORT}/{resource}")).response, 10)
        finally:
            await ctx.shutdown()
    asyncio.run(go())


def wait_servers(timeout=90):
    """Tunggu broker (TCP) dan CoAP server (UDP, lewat permintaan DELETE) benar-benar siap."""
    import socket
    t0 = time.time()
    while True:
        try:
            socket.create_connection((config.MQTT_HOST, config.MQTT_PORT), timeout=1).close()
            break
        except OSError:
            if time.time() - t0 > timeout:
                raise TimeoutError("broker MQTT tidak siap; lihat broker.out")
            time.sleep(0.5)
    while True:
        try:
            coap_reset("m2c")
            coap_reset("c2m")
            break
        except Exception:
            if time.time() - t0 > timeout:
                raise TimeoutError("CoAP server tidak siap; lihat coap_server.out")
            time.sleep(0.5)
    print("[siap] broker dan CoAP server aktif", flush=True)


def collect_environment(path, args):
    import importlib.metadata as md
    cpu = "?"
    try:
        for line in open("/proc/cpuinfo", encoding="utf-8"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        cpu = platform.processor() or "?"
        if os.name == "nt":                      # Windows: nama prosesor sebenarnya dari registry
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                    cpu = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
            except Exception:
                pass
    mem = "?"
    try:
        import psutil
        mem = f"{psutil.virtual_memory().total/1e9:.1f} GB"
    except Exception:
        pass
    env = {
        "waktu_mulai": time.strftime("%Y-%m-%d %H:%M:%S"),
        "os": platform.platform(), "python": platform.python_version(),
        "cpu_model": cpu, "cpu_logical_core": os.cpu_count(), "ram": mem,
        "library": {n: md.version(n) for n in ("aiocoap", "amqtt", "paho-mqtt", "scapy", "psutil")},
        "mqtt_broker": f"{config.MQTT_HOST}:{config.MQTT_PORT}/tcp", "coap_server": f"{config.COAP_HOST}:{config.COAP_PORT}/udp",
        "parameter": vars(args),
    }
    json.dump(env, open(path, "w", encoding="utf-8"), indent=2)
    return env


def _run_job_once(job, out, args, attempt=1):
    """Satu percobaan menjalankan skenario/arah/pengulangan. Mengembalikan catatan manifest."""
    d = job["direction"]
    jdir = os.path.join(out, job["scenario"], f"rep{job['rep']:02d}", d)
    os.makedirs(jdir, exist_ok=True)
    tag = f"{d}-{job['scenario']}-r{job['rep']:02d}" + (f"-a{attempt}" if attempt > 1 else "")
    ready = [os.path.join(jdir, "ready_conv"), os.path.join(jdir, "ready_dest")]
    for f in ready:                      # sisa percobaan sebelumnya jangan dianggap "siap"
        if os.path.exists(f):
            os.remove(f)
    procs = []
    res = config.DIRECTIONS[d]["resource"]
    try:
        coap_reset(res)
        conv = spawn([PY, script("conversion_server.py"), "--direction", d,
                                 "--log", os.path.join(jdir, "conv.csv"), "--cpu-log", os.path.join(jdir, "cpu.csv"),
                                 "--ready", ready[0], "--poll-interval", str(args.poll_interval)],
                                stdout=open(os.path.join(jdir, "conv.out"), "w"), stderr=subprocess.STDOUT, cwd=HERE)
        procs.append(conv)
        if d == "m2c":
            dest = spawn([PY, script("coap_get_client.py"), "--log", os.path.join(jdir, "verify.csv"),
                                     "--ready", ready[1], "--interval", "1.0"],
                                    stdout=open(os.path.join(jdir, "dest.out"), "w"), stderr=subprocess.STDOUT, cwd=HERE)
        else:
            dest = spawn([PY, script("mqtt_subscriber.py"), "--log", os.path.join(jdir, "dest.csv"),
                                     "--ready", ready[1]],
                                    stdout=open(os.path.join(jdir, "dest.out"), "w"), stderr=subprocess.STDOUT, cwd=HERE)
        procs.append(dest)
        wait_files(ready)
        src_cmd = [PY, script("mqtt_publisher.py" if d == "m2c" else "coap_post_client.py"),
                   "--tag", tag, "--rate", str(job["rate_per_s"]), "--count", str(job["count"]),
                   "--payload-bytes", str(args.payload_bytes), "--log", os.path.join(jdir, "source.csv")]
        if os.environ.get("SISTER_TEST_FAIL_FIRST") and attempt == 1 and job["rep"] == 1 and d == "m2c":
            src_cmd = [PY, "-c", "import sys; sys.exit(3)"]      # hanya untuk menguji mekanisme ulang
        t_start = time.time()
        src = subprocess.Popen(src_cmd, stdout=open(os.path.join(jdir, "source.out"), "w"),
                               stderr=subprocess.STDOUT, cwd=HERE)
        if os.environ.get("SISTER_TEST_CONV_DIE_FIRST") and attempt == 1 and job["rep"] == 1 and d == "c2m":
            time.sleep(1.5)
            conv.kill()                  # hanya untuk menguji deteksi conversion server yang mati
        src.wait()
        time.sleep(args.drain)           # beri waktu antrean conversion dan polling terakhir
        conv_alive = all(p.poll() is None for p in procs)    # conversion server dan penerima harus hidup sampai akhir
    finally:
        for p in procs:
            stop_proc(p)
            cleanup_stop(p)
    rec = dict(job, tag=tag, dir=os.path.relpath(jdir, out), payload_bytes=args.payload_bytes,
               started=t_start, finished=time.time(), source_rc=src.returncode, conv_alive=conv_alive)
    print(f"[run] {job['scenario']} rep{job['rep']:02d} {d}: rate={job['rate_per_s']:.4f}/s n={job['count']} "
          f"selesai {rec['finished']-t_start:.0f}s" + (f" (percobaan ke-{attempt})" if attempt > 1 else ""), flush=True)
    return rec


def source_ok(jdir, rec):
    """Job dianggap sah bila proses sumber keluar normal dan SEMUA pesan tercatat terkirim."""
    p = os.path.join(jdir, "source.csv")
    if rec.get("source_rc") != 0 or not os.path.exists(p) or not rec.get("conv_alive", True):
        return False
    import csv
    with open(p, newline="", encoding="utf-8") as f:
        n = sum(1 for r in csv.DictReader(f) if r.get("event") == "sent")
    return n == rec["count"]


def run_job(job, out, args, max_attempt=3):
    """Jalankan job; ulangi otomatis jika sumber gagal mengirim (mis. proses lambat start di Windows)."""
    jdir = os.path.join(out, job["scenario"], f"rep{job['rep']:02d}", job["direction"])
    for attempt in range(1, max_attempt + 1):
        rec = _run_job_once(job, out, args, attempt)
        if source_ok(jdir, rec):
            rec["attempt"] = attempt
            return rec
        print(f"[peringatan] {job['scenario']} rep{job['rep']:02d} {job['direction']}: pesan terkirim tidak lengkap atau proses conversion/penerima mati "
              f"(percobaan {attempt}/{max_attempt}), diulang", flush=True)
    rec["attempt"] = max_attempt
    rec["gagal"] = True
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=10.0, help="durasi tiap pengulangan matriks (menit)")
    ap.add_argument("--matrix-reps", type=int, default=10)
    ap.add_argument("--only-matrix-reps", default="", help="hanya jalankan pengulangan matriks ini, mis. '9' atau '3,9' (untuk mengulang job yang gagal)")
    ap.add_argument("--matrix-step", type=int, default=10, help="kenaikan laju (pesan/menit) tiap pengulangan")
    ap.add_argument("--rate-tests", default="10,20", help="laju uji dalam pesan/detik, dipisah koma ('' = lewati)")
    ap.add_argument("--rate-count", type=int, default=200)
    ap.add_argument("--rate-reps", type=int, default=3)
    ap.add_argument("--payload-bytes", type=int, default=config.DEFAULT_PAYLOAD_BYTES)
    ap.add_argument("--poll-interval", type=float, default=config.POLL_INTERVAL)
    ap.add_argument("--drain", type=float, default=5.0, help="detik menunggu setelah pengiriman selesai")
    ap.add_argument("--sequential", action="store_true", help="jalankan arah satu per satu (bukan bersamaan)")
    ap.add_argument("--skip-matrix", action="store_true")
    ap.add_argument("--external-servers", action="store_true", help="broker dan CoAP server sudah berjalan di tempat lain")
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    collect_environment(os.path.join(out, "environment.json"), args)

    servers = []
    if not args.external_servers:
        servers.append(spawn([PY, script("broker.py"), "--log", os.path.join(out, "broker.log")],
                                        stdout=open(os.path.join(out, "broker.out"), "w"), stderr=subprocess.STDOUT, cwd=HERE))
        servers.append(spawn([PY, script("coap_server.py"), "--log", os.path.join(out, "coap_server.csv")],
                                        stdout=open(os.path.join(out, "coap_server.out"), "w"), stderr=subprocess.STDOUT, cwd=HERE))
        wait_servers()

    plan = []   # daftar kelompok job; job dalam satu kelompok boleh bersamaan
    if not args.skip_matrix:
        only = {int(x) for x in args.only_matrix_reps.split(",") if x.strip()}
        for k in range(1, args.matrix_reps + 1):
            if only and k not in only:
                continue
            rpm = args.matrix_step * k
            grp = [dict(scenario="matrix", rep=k, direction=d, rate_per_min=rpm, rate_per_s=rpm / 60.0,
                        count=max(1, round(rpm * args.minutes)), minutes=args.minutes)
                   for d in ("m2c", "c2m")]
            plan.append(grp)
    for r in [x for x in args.rate_tests.split(",") if x.strip()]:
        rate = float(r)
        for k in range(1, args.rate_reps + 1):
            plan.append([dict(scenario=f"rate{int(rate)}", rep=k, direction=d, rate_per_min=rate * 60, rate_per_s=rate,
                              count=args.rate_count, minutes=args.rate_count / rate / 60.0) for d in ("m2c", "c2m")])

    manifest, lock = [], threading.Lock()
    try:
        for grp in plan:
            if args.sequential:
                for j in grp:
                    manifest.append(run_job(j, out, args))
            else:
                ths = []
                def work(j):
                    rec = run_job(j, out, args)
                    with lock:
                        manifest.append(rec)
                for j in grp:
                    t = threading.Thread(target=work, args=(j,))
                    t.start(); ths.append(t)
                for t in ths:
                    t.join()
            json.dump(manifest, open(os.path.join(out, "manifest.json"), "w", encoding="utf-8"), indent=1)
    finally:
        for p in servers:
            stop_proc(p)
            cleanup_stop(p)
    print(f"[selesai] manifest: {os.path.join(out, 'manifest.json')}", flush=True)


if __name__ == "__main__":
    main()
