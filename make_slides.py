"""Membuat slide presentasi (maks. 12) otomatis dari hasil eksperimen.

    python make_slides.py --run results/final --out slide.pptx
"""
import argparse
import json
import os

import pandas as pd
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Cm, Pt

INK = RGBColor(0x1A, 0x1A, 0x1A)
GREY = RGBColor(0x66, 0x66, 0x66)
ACC = RGBColor(0x1F, 0x4E, 0x79)


def fmt(x, nd=2):
    return "-" if pd.isna(x) else f"{x:.{nd}f}".replace(".", ",")


class Deck:
    def __init__(self):
        self.p = Presentation()
        self.p.slide_width, self.p.slide_height = Cm(33.867), Cm(19.05)
        self.blank = self.p.slide_layouts[6]
        self.n = 0

    def slide(self, title, notes=""):
        s = self.p.slides.add_slide(self.blank); self.n += 1
        tb = s.shapes.add_textbox(Cm(1.8), Cm(0.9), Cm(30), Cm(2.2)); tf = tb.text_frame; tf.word_wrap = True
        r = tf.paragraphs[0].add_run(); r.text = title; r.font.size = Pt(30); r.font.bold = True; r.font.color.rgb = INK; r.font.name = "Calibri"
        ln = s.shapes.add_shape(1, Cm(1.8), Cm(3.0), Cm(4), Cm(0.14)); ln.fill.solid(); ln.fill.fore_color.rgb = ACC; ln.line.fill.background()
        ft = s.shapes.add_textbox(Cm(1.8), Cm(17.6), Cm(30), Cm(1)); fr = ft.text_frame.paragraphs[0].add_run()
        fr.text = f"Replikasi Server Konversi MQTT dan CoAP · {self.n}"; fr.font.size = Pt(11); fr.font.color.rgb = GREY
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    def text(self, s, items, x=1.8, y=3.6, w=30, h=13, size=20, gap=8):
        tb = s.shapes.add_textbox(Cm(x), Cm(y), Cm(w), Cm(h)); tf = tb.text_frame; tf.word_wrap = True
        for i, it in enumerate(items):
            lvl = 1 if it.startswith("  ") else 0
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.space_after = Pt(gap); para.level = 0
            r = para.add_run(); r.text = ("• " if lvl == 0 else "– ") + it.strip()
            r.font.size = Pt(size - 3 * lvl); r.font.color.rgb = INK if lvl == 0 else GREY; r.font.name = "Calibri"
            if lvl:
                para.left_indent = Cm(1)
        return tb

    def table(self, s, header, rows, x=1.8, y=4.0, w=30, size=15, rowh=1.1):
        t = s.shapes.add_table(len(rows) + 1, len(header), Cm(x), Cm(y), Cm(w), Cm(rowh * (len(rows) + 1))).table
        for j, hd in enumerate(header):
            c = t.cell(0, j); c.text = hd; c.fill.solid(); c.fill.fore_color.rgb = ACC
            for p in c.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(size); r.font.bold = True; r.font.color.rgb = RGBColor(255, 255, 255)
        for i, row in enumerate(rows, 1):
            for j, v in enumerate(row):
                c = t.cell(i, j); c.text = str(v); c.fill.solid(); c.fill.fore_color.rgb = RGBColor(0xF4, 0xF4, 0xF4) if i % 2 else RGBColor(255, 255, 255)
                for p in c.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(size); r.font.color.rgb = INK

    def pic(self, s, path, x, y, w=None, h=None):
        if os.path.exists(path):
            s.shapes.add_picture(path, Cm(x), Cm(y), width=Cm(w) if w else None, height=Cm(h) if h else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True); ap.add_argument("--out", default=None); ap.add_argument("--kelompok", default="kelompok.json")
    ap.add_argument("--gabungan", default=None, help="folder hasil gabung_hasil.py")
    ap.add_argument("--bukti", nargs="*", default=[], help="gambar bukti Wireshark (lalu lintas dua protokol, arah CoAP ke MQTT)")
    a = ap.parse_args()
    run = os.path.abspath(a.run); an = os.path.join(run, "analysis"); out = a.out or os.path.join(run, "slide.pptx")
    env = json.load(open(os.path.join(run, "environment.json"), encoding="utf-8")); prm = env["parameter"]; kel = json.load(open(a.kelompok, encoding="utf-8"))
    S = pd.read_csv(os.path.join(an, "summary_runs.csv")); M = S[S.scenario == "matrix"]
    Mm, Mc = M[M.direction == "m2c"], M[M.direction == "c2m"]
    RT = pd.read_csv(os.path.join(an, "tabel_rate_vs_artikel.csv")) if os.path.exists(os.path.join(an, "tabel_rate_vs_artikel.csv")) else pd.DataFrame()
    G = pd.read_csv(os.path.join(a.gabungan, "tabel_antar_laptop.csv")) if a.gabungan and os.path.exists(os.path.join(a.gabungan, "tabel_antar_laptop.csv")) else pd.DataFrame()
    bicara = kel.get("bicara", {})

    def pb(key):                        # catatan pembicara dari kelompok.json
        return (f"Pembicara: {bicara[key]}. " if key in bicara else "")
    d = Deck()

    s = d.slide("Replikasi Server Konversi MQTT dan CoAP", "Perkenalan kelompok (±15 dtk).")
    d.text(s, ["Proyek Kelompok · " + kel["mata_kuliah"]] + [f"{m['nama']} — {m['nim']}" for m in kel["anggota"]], y=4.5, size=22, gap=12)

    s = d.slide("Masalah: dua protokol IoT yang tidak saling mengerti",
                pb("masalah") + "2 menit: MQTT push lewat broker, CoAP request/response dan hanya menyimpan nilai terakhir.")
    d.table(s, ["", "MQTT", "CoAP"], [["Pola", "Publish/subscribe via broker", "Request/response (GET/POST)"],
                                      ["Transport", "TCP, port 1883", "UDP, port 5683"],
                                      ["Penerima data", "Didorong (push) ke pelanggan", "Harus meminta (polling)"],
                                      ["Penyimpanan", "Broker meneruskan pesan", "Server menyimpan nilai TERAKHIR"]], y=4.2, size=17, rowh=1.5)
    d.text(s, ["Solusi: conversion server yang menjembatani dua arah (R1 MQTT→CoAP, R2 CoAP→MQTT) lalu diukur kinerjanya."], y=12.5, size=19)

    s = d.slide("Arsitektur sistem", pb("arsitektur") + "3 menit untuk slide arsitektur, alur kerja, dan bukti jaringan. Tunjukkan alamat dan port; conversion server hanya klien.")
    d.pic(s, os.path.join(an, "fig_arsitektur.png"), 3.5, 3.6, w=27)
    d.text(s, [f"Broker {env['mqtt_broker']}  ·  CoAP server {env['coap_server']}  ·  semua dalam satu mesin (loopback)"], y=15.2, size=15)

    s = d.slide("Alur kerja dua arah dan mekanisme pendukung", "Jelaskan polling 1 detik pada R2, lalu deduplikasi dan pencegahan loop.")
    d.text(s, ["R1 MQTT→CoAP: publisher → topik sister/m2c → conversion server (validasi) → CoAP POST /m2c → server CoAP menyimpan nilai terakhir",
               "R2 CoAP→MQTT: klien POST /c2m → conversion server GET /c2m tiap 1 dtk → publish topik sister/c2m → subscriber",
               "Deduplikasi (last_id + himpunan ID) dan pencegahan loop (origin + hops)",
               "Validasi pesan, log CSV per peristiwa (hash SHA-256), CPU dan memori per detik (psutil)"], size=20, gap=14)

    s = d.slide("Bukti jaringan: Wireshark pada loopback", "Dua protokol terlihat bersamaan: MQTT di TCP 1883, CoAP di UDP 5683. Pesan CoAP ±1,2 KB dipecah dua blok.")
    imgs = [x for x in a.bukti if os.path.exists(x)]
    for i, img in enumerate(imgs[:2]):
        d.pic(s, img, 3.4, 3.6 + i * 5.4, w=27)
    d.text(s, ["Atas: MQTT Publish/Ack (TCP 1883) bergantian dengan CoAP POST/ACK (UDP 5683). Bawah: arah CoAP→MQTT, CoAP GET /c2m lalu MQTT Publish sister/c2m."],
           y=14.6, size=15, gap=4)
    d.text(s, ["Pesan ±1,2 KB dikirim sebagai dua blok CoAP; tiap Publish MQTT tampak dua kali karena dua koneksi TCP (publisher→broker, broker→conversion server)."],
           y=16.0, size=15)

    s = d.slide("Skenario dan metrik", pb("hasil") + "Hasil, perbandingan, dan keterbatasan: 3 menit.")
    d.text(s, [f"A. Matriks: {prm['matrix_reps']} pengulangan × {prm['minutes']:g} menit, laju naik {prm['matrix_step']} pesan/menit tiap pengulangan, dua arah bersamaan",
               f"B. Seperti artikel: {prm['rate_count']} pesan pada 10 dan 20 pesan/dtk, {prm['rate_reps']} ulangan",
               "Metrik: keberhasilan konversi, conversion loss, delay konversi, delay ujung ke ujung, CPU/memori, integritas hash",
               f"Payload {prm['payload_bytes']} byte (artikel 200 KB — dapat diulang dengan --payload-bytes 204800)"], size=20, gap=14)

    s = d.slide("Hasil matriks: keberhasilan dan delay",
                "Bacakan angka dari tabel; jelaskan perbedaan e2e dan konversi.")
    rows = [["MQTT→CoAP", fmt(Mm.success_pct.mean(), 2) + " %", fmt(Mm.e2e_mean_s.mean() * 1000, 1) + " ms", fmt(Mm.conv_mean_s.mean() * 1000, 2) + " ms", fmt(Mm.cpu_mean.mean(), 2) + " %"],
            ["CoAP→MQTT", fmt(Mc.success_pct.mean(), 2) + " %", fmt(Mc.e2e_mean_s.mean() * 1000, 1) + " ms", fmt(Mc.conv_mean_s.mean() * 1000, 2) + " ms", fmt(Mc.cpu_mean.mean(), 2) + " %"]]
    d.table(s, ["Arah", "Keberhasilan", "Delay e2e", "Delay konversi", "CPU rerata"], rows, y=4.0, size=17, rowh=1.4)
    d.pic(s, os.path.join(an, "fig_matrix_e2e_c2m.png"), 1.8, 8.4, w=14.5)
    d.pic(s, os.path.join(an, "fig_matrix_loss_c2m.png"), 17.4, 8.4, w=14.5)

    s = d.slide("10 dan 20 pesan/detik vs artikel", "Loss c2m berasal dari polling 1 dtk + state tunggal.")
    if not RT.empty:
        rr = []
        for _, q in RT.sort_values(["direction", "rate_per_s"]).iterrows():
            rr.append(["MQTT→CoAP" if q.direction == "m2c" else "CoAP→MQTT", f"{int(q.rate_per_s)}/dtk", fmt(q.loss_pct, 1) + " %", fmt(q.artikel_loss_pct, 1) + " %",
                       fmt(q.e2e_mean_s * 1000, 1) + " ms", (fmt(q.artikel_delay_s, 1) + " s") if q.direction == "m2c" else (fmt(q.artikel_delay_s * 1000, 0) + " ms")])
        d.table(s, ["Arah", "Laju", "Loss kami", "Loss artikel", "Delay e2e kami", "Delay artikel"], rr, y=4.0, size=16, rowh=1.4)
    d.text(s, ["Loss CoAP→MQTT ≈ 1 − 1/(laju·T): 90 % dan 95 % — cocok dengan artikel",
               "Delay MQTT→CoAP artikel (~52 dtk) jauh berbeda; kemungkinan terkait payload 200 KB, antrean, perangkat, dan definisi timestamp (tidak diuji satu per satu)"], y=12.4, size=18, gap=10)

    if not G.empty:
        s = d.slide("Perbandingan empat laptop", "Hasil fungsional sama; yang berbeda hanya delay dan CPU, mengikuti spesifikasi dan beban mesin.")
        rows = [[g.laptop, g.cpu.replace("Intel(R) Core(TM) ", "").replace(" CPU @ 2.50GHz", "").replace("13th Gen ", "").replace("11th Gen ", "").replace(" with Radeon Graphics", ""),
                 fmt(g.sukses_m2c_pct, 1) + " %", fmt(g.sukses_c2m_pct, 1) + " %", fmt(g.e2e_c2m_ms, 0) + " ms", fmt(g.cpu_m2c_pct, 2) + " %"] for g in G.itertuples()]
        d.table(s, ["Laptop", "Prosesor", "Sukses M→C", "Sukses C→M", "Delay e2e C→M", "CPU M→C"], rows, y=4.0, size=15, rowh=1.25)
        d.pic(s, os.path.join(a.gabungan, "fig_antar_laptop.png"), 3.3, 10.6, w=27.2)

    s = d.slide("Analisis dan keterbatasan")
    d.text(s, ["MQTT→CoAP andal; CoAP→MQTT dibatasi interval polling dan state tunggal CoAP",
               "Delay c2m didominasi menunggu polling, bukan proses konversi",
               "Batas: satu mesin (loopback), broker Python murni, payload bukan 200 KB, tafsir '10×' adalah asumsi",
               "Perbaikan: CoAP Observe (RFC 7641), polling lebih rapat, antrean di sisi CoAP"], size=21, gap=14)

    s = d.slide("Demo langsung (5 menit)", pb("demo") + "Tiap arah ±2,5 menit. Siapkan 4 terminal di folder repo dengan .venv aktif.")
    d.text(s, ["Terminal 1-3: python broker.py · python coap_server.py · python conversion_server.py --direction both --log logs/conv.csv",
               "R1 MQTT→CoAP: python mqtt_publisher.py --tag demo --rate 1 --count 20 --log logs/pub.csv, lalu python coap_get_client.py --resource m2c --log logs/get.csv",
               "R2 CoAP→MQTT: python mqtt_subscriber.py --log logs/sub.csv, lalu python coap_post_client.py --tag demo --rate 1 --count 20 --log logs/post.csv",
               "Tunjukkan log CSV (conv.csv) dan tangkapan paket Wireshark"], size=18, gap=12)

    s = d.slide("Kesimpulan dan pembagian kerja", "Kesimpulan, lalu tanya jawab dan verifikasi individu (5–7 menit); semua anggota menjawab.")
    d.text(s, ["Server konversi dua arah berfungsi; hasil selaras dengan artikel pada loss CoAP→MQTT, dan konsisten di empat laptop"] +
           [f"{m['nama']}: {m.get('ringkas', m['kontribusi'])}" for m in kel["anggota"]] + ["Tanya jawab"], size=18, gap=10)
    d.p.save(out); print("[slides] ->", out, d.n, "slide")


if __name__ == "__main__":
    main()
