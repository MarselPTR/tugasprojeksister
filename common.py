"""Fungsi bersama: format pesan, timestamp, payload (scapy), logging CSV terstruktur."""
import csv
import hashlib
import json
import os
import signal
import tempfile
import threading
import time

REQUIRED_FIELDS = ("id", "sequence", "sent_ts", "source", "origin", "hops", "payload")


if os.name == "nt" and hasattr(time, "perf_counter"):
    # Jam dinding Windows lama beresolusi ~15 ms; jangkar perf_counter memberi presisi mikrodetik.
    _ANCHOR = time.time() - time.perf_counter()

    def now() -> float:
        return _ANCHOR + time.perf_counter()
else:
    def now() -> float:
        """Timestamp epoch (detik, float). Satu mesin: jam sama. Antar-host: sinkronkan NTP."""
        return time.time()


# ---------------------------------------------------------------- penghentian proses lintas-OS
USE_STOPFILE = os.name == "nt" or os.environ.get("SISTER_STOPFILE") == "1"


def stop_file(pid: int) -> str:
    return os.path.join(tempfile.gettempdir(), f"sister_stop_{pid}")


def install_stop(stop, loop=None):
    """Pasang pemicu berhenti. `stop` = asyncio.Event (jika `loop` diberikan) atau threading.Event.
    Linux/macOS: sinyal SIGINT/SIGTERM. Windows: Ctrl+C atau berkas penanda (dibuat orkestrator),
    karena Windows tidak punya SIGTERM yang bisa ditangani dengan rapi."""
    def trigger(*_):
        if loop is not None:
            loop.call_soon_threadsafe(stop.set)
        else:
            stop.set()

    for s in (signal.SIGINT, signal.SIGTERM):
        try:
            if loop is not None and not USE_STOPFILE:
                loop.add_signal_handler(s, stop.set)
            else:
                signal.signal(s, trigger)
        except (NotImplementedError, ValueError, OSError, RuntimeError):
            pass
    if USE_STOPFILE:
        path = os.environ.get("SISTER_STOP_PATH") or stop_file(os.getpid())   # jalur unik dari orkestrator
        try:                             # sisa berkas lama dari proses lain ber-PID sama (PID Windows cepat dipakai ulang)
            os.remove(path)
        except OSError:
            pass

        def watch():
            while not os.path.exists(path):
                time.sleep(0.3)
            try:
                os.remove(path)
            except OSError:
                pass
            print(f"[stop] berkas penanda ditemukan ({path}); proses berhenti", flush=True)
            trigger()
        threading.Thread(target=watch, daemon=True).start()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- payload (scapy)
def make_base_payload(n_bytes: int) -> str:
    """Bangkitkan payload acak sepanjang n_bytes memakai paket generator scapy (RandString)."""
    from scapy.volatile import RandString
    chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    return str(RandString(n_bytes, chars=chars))


def payload_for(base: str, seq: int) -> str:
    """Payload unik per pesan dengan cara rotasi (murah, tetapi isi tiap pesan berbeda)."""
    k = seq % len(base)
    return base[k:] + base[:k]


# ---------------------------------------------------------------- format pesan
def build_message(tag: str, seq: int, source: str, origin: str, base_payload: str) -> dict:
    """Pesan uji: ID unik (tag + sequence), sequence, sent_ts (diisi saat akan dikirim), payload."""
    return {
        "id": f"{tag}-{seq:06d}",
        "sequence": seq,
        "sent_ts": 0.0,
        "source": source,
        "origin": origin,   # "mqtt" atau "coap": dipakai pencegah loop
        "hops": 0,          # jumlah kali melewati conversion server: pencegah loop
        "payload": payload_for(base_payload, seq),
    }


def validate_message(m) -> tuple:
    """Kembalikan (valid, alasan). Dipakai conversion server pada tahap validasi struktur."""
    if not isinstance(m, dict):
        return False, "bukan objek JSON"
    for f in REQUIRED_FIELDS:
        if f not in m:
            return False, f"field '{f}' tidak ada"
    if not isinstance(m["id"], str) or not isinstance(m["payload"], str):
        return False, "tipe field salah"
    return True, "ok"


# ---------------------------------------------------------------- logging CSV
class EventLog:
    """Log CSV terstruktur, aman untuk banyak thread. Kolom tetap: ts,event,message_id,sha,extra."""

    FIELDS = ["ts", "event", "message_id", "sha", "extra"]

    def __init__(self, path: str, append: bool = False):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        new = not (append and os.path.exists(path))
        self._f = open(path, "a" if append else "w", newline="", buffering=1)
        self._w = csv.writer(self._f)
        self._lock = threading.Lock()
        if new:
            self._w.writerow(self.FIELDS)

    def write(self, event: str, message_id: str = "", sha_val: str = "", extra="", ts=None):
        if isinstance(extra, (dict, list)):
            extra = json.dumps(extra, separators=(",", ":"))
        with self._lock:
            self._w.writerow([f"{(ts if ts is not None else now()):.6f}", event, message_id, sha_val, extra])

    def close(self):
        with self._lock:
            self._f.close()


def touch(path: str):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    open(path, "w").close()
