"""Bukti konektivitas: tangkap paket MQTT (TCP 1883) dan CoAP (UDP 5683) dengan scapy.

Jalankan SEBELUM eksperimen (butuh hak admin/root; di Windows pasang Npcap):
    python capture.py --iface <nama_interface> --seconds 60 --out results/capture.pcap
Pada loopback (satu laptop) di Windows gunakan interface 'Npcap Loopback Adapter'.
Ringkasan (jumlah paket per protokol) dicetak dan disimpan ke <out>.txt
"""
import argparse
from collections import Counter

from scapy.all import TCP, UDP, IP, IPv6, sniff, wrpcap

from config import COAP_PORT, MQTT_PORT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default=None)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--out", default="results/capture.pcap")
    a = ap.parse_args()
    flt = f"tcp port {MQTT_PORT} or udp port {COAP_PORT}"
    pk = sniff(iface=a.iface, filter=flt, timeout=a.seconds)
    wrpcap(a.out, pk)
    c = Counter()
    for p in pk:
        if p.haslayer(TCP):
            c["MQTT/TCP"] += 1
        elif p.haslayer(UDP):
            c["CoAP/UDP"] += 1
    lines = [f"filter: {flt}", f"total paket: {len(pk)}"] + [f"{k}: {v}" for k, v in c.items()]
    open(a.out + ".txt", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
