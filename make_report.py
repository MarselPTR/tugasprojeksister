"""Menyusun laporan teknis (.docx) otomatis dari hasil eksperimen.

    python make_report.py --run results/final --out laporan.docx
Angka, tabel, dan grafik diambil dari <run>/analysis. Isi kontribusi anggota di kelompok.json.
Setelah itu buka di Word, periksa, lalu Save As PDF (batas 10 halaman).
"""
import argparse
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

FONT = "Times New Roman"


import re


def add_marked(p, t, bold=False, italic=False, size=None):
    """Isi paragraf dari teks dengan penanda **tebal**, *miring*, `kode`."""
    for tok in re.split(r"(\*\*.+?\*\*|\*[^*\s][^*]*?\*|`.+?`)", t):
        if not tok:
            continue
        b, i, f = bold, italic, None
        if tok.startswith("**"):
            tok, b = tok[2:-2], True
        elif tok.startswith("`"):
            tok, f = tok[1:-1], "Consolas"
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            tok, i = tok[1:-1], True
        r = p.add_run(tok); r.bold = b; r.italic = i
        if f:
            r.font.name = f
        if size:
            r.font.size = Pt(size)


def os_name(raw):
    """'Windows-11-10.0.26200-SP0' -> 'Windows 11 (build 26200)'."""
    parts = str(raw).split("-")
    if len(parts) >= 3 and parts[0] == "Windows":
        return f"Windows {parts[1]} (build {parts[2].split('.')[-1]})"
    return str(raw)


def fmt(x, nd=2):
    if pd.isna(x):
        return "-"
    return f"{x:.{nd}f}".replace(".", ",")


def ms(x, nd=1):
    return "-" if pd.isna(x) else fmt(x * 1000, nd)


def arch_figure(path):
    fig, ax = plt.subplots(figsize=(7.2, 2.7), dpi=200)
    ax.set_xlim(0, 100); ax.set_ylim(0, 40); ax.axis("off")

    def box(x, y, w, h, t, fs=7):
        ax.add_patch(plt.Rectangle((x, y), w, h, fill=False, lw=1.0))
        ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=fs)

    def arr(x1, y1, x2, y2, t="", dy=1.6):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="->", lw=0.9))
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + dy, t, ha="center", fontsize=6)
    box(1, 24, 17, 10, "MQTT\nPublisher\n(sumber R1)")
    box(30, 24, 17, 10, "MQTT Broker\n(amqtt)\nTCP 1883")
    box(58, 14, 18, 12, "Conversion\nServer\n(m2c + c2m)", 7.5)
    box(83, 24, 16, 10, "CoAP Server\n(aiocoap)\nUDP 5683")
    box(1, 3, 17, 10, "MQTT\nSubscriber\n(tujuan R2)")
    box(83, 3, 16, 10, "CoAP Client\nPOST\n(sumber R2)")
    arr(18, 29, 30, 29, "publish")
    arr(47, 29, 58, 23, "subscribe", 1.8)
    arr(76, 23, 83, 29, "POST", 1.8)
    arr(91, 13, 91, 24, "")
    ax.text(92.5, 18.5, "POST\n(R2)", fontsize=6, va="center")
    arr(76, 18, 83, 24, "GET 1 dtk", -4)
    arr(58, 16, 47, 26, "publish", -3.2)
    arr(30, 26, 18, 10, "deliver", 2.5)
    ax.text(50, 38, "R1 (m2c): MQTT → CoAP        R2 (c2m): CoAP → MQTT", ha="center", fontsize=7.5, weight="bold")
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def set_cell_borders(table):
    tbl = table._tbl
    pr = tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for e in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{e}")
        el.set(qn("w:val"), "single"); el.set(qn("w:sz"), "4"); el.set(qn("w:color"), "000000")
        b.append(el)
    pr.append(b)


class R:
    def __init__(self):
        self.d = Document()
        s = self.d.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2.2); s.top_margin = Cm(2.0); s.bottom_margin = Cm(2.0)
        st = self.d.styles["Normal"]
        st.font.name = FONT; st.font.size = Pt(10.5)
        st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        st.paragraph_format.space_after = Pt(4); st.paragraph_format.line_spacing = 1.08
        for n, sz in (("Heading 1", 12.5), ("Heading 2", 11)):
            h = self.d.styles[n]; h.font.name = FONT; h.font.size = Pt(sz); h.font.bold = True
            h.font.color.rgb = None; h.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
            h.paragraph_format.space_before = Pt(8); h.paragraph_format.space_after = Pt(3)
            h.paragraph_format.keep_with_next = True
        self.tn = 0; self.fn = 0

    def h(self, t, lv=1):
        p = self.d.add_heading(t, lv)
        for r in p.runs:
            r.font.name = FONT; r.font.color.rgb = None
        return p

    def p(self, t, bold=False, italic=False, align=WD_ALIGN_PARAGRAPH.JUSTIFY, size=None):
        p = self.d.add_paragraph(); p.alignment = align
        add_marked(p, t, bold, italic, size)
        return p

    def bullets(self, items):
        for t in items:
            p = self.d.add_paragraph(style="List Bullet"); p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.space_after = Pt(1)
            add_marked(p, t)

    def table(self, header, rows, caption, widths=None, size=8.5):
        self.tn += 1
        c = self.p(f"**Tabel {self.tn}.** {caption}", italic=False, align=WD_ALIGN_PARAGRAPH.CENTER, size=9.5)
        c.paragraph_format.keep_with_next = True; c.paragraph_format.space_before = Pt(4)
        t = self.d.add_table(rows=1, cols=len(header)); t.alignment = WD_TABLE_ALIGNMENT.CENTER
        set_cell_borders(t)
        for i, hd in enumerate(header):
            cell = t.rows[0].cells[i]; cell.text = ""
            r = cell.paragraphs[0].add_run(hd); r.bold = True; r.font.size = Pt(size)
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        for row in rows:
            cs = t.add_row().cells
            for i, v in enumerate(row):
                cs[i].text = ""
                r = cs[i].paragraphs[0].add_run(str(v)); r.font.size = Pt(size)
                cs[i].paragraphs[0].paragraph_format.space_after = Pt(0)
                if i > 0 or len(row) == 1:
                    cs[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER if len(str(v)) < 16 else WD_ALIGN_PARAGRAPH.LEFT
        if widths:
            t.autofit = False
            for i, w in enumerate(widths):
                t.columns[i].width = Cm(w)          # lebar kolom di tblGrid (dipakai LibreOffice/Word)
            for row in t.rows:
                for i, w in enumerate(widths):
                    row.cells[i].width = Cm(w)
        for ri, row in enumerate(t.rows):          # baris tidak terpotong dan tabel kecil tidak terpisah antar halaman
            trpr = row._tr.get_or_add_trPr(); cs_ = OxmlElement("w:cantSplit"); trpr.append(cs_)
            if len(t.rows) <= 14 and ri < len(t.rows) - 1:
                for c_ in row.cells:
                    for p_ in c_.paragraphs:
                        p_.paragraph_format.keep_with_next = True
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    def fig(self, path, w_cm, caption):
        self.fn += 1
        p = self.d.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = Pt(0)
        p.add_run().add_picture(path, width=Cm(w_cm))
        self.p(f"**Gambar {self.fn}.** {caption}", align=WD_ALIGN_PARAGRAPH.CENTER, size=9.5)

    def fig_grid(self, paths, w_cm, caption):
        """paths: list baris (kiri, kanan)."""
        self.fn += 1
        t = self.d.add_table(rows=len(paths), cols=2); t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, (a, b) in enumerate(paths):
            for j, pth in enumerate((a, b)):
                c = t.rows[i].cells[j]; c.text = ""
                par = c.paragraphs[0]; par.alignment = WD_ALIGN_PARAGRAPH.CENTER; par.paragraph_format.space_after = Pt(0)
                par.paragraph_format.keep_with_next = True
                par.add_run().add_picture(pth, width=Cm(w_cm))
        self.p(f"**Gambar {self.fn}.** {caption}", align=WD_ALIGN_PARAGRAPH.CENTER, size=9.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--kelompok", default="kelompok.json")
    ap.add_argument("--gabungan", default=None, help="folder hasil gabung_hasil.py (perbandingan antar laptop)")
    ap.add_argument("--bukti", nargs="*", default=[], help="gambar bukti Wireshark (urut: lalu lintas dua protokol, detail paket CoAP, arah CoAP ke MQTT)")
    ap.add_argument("--pcap-info", default="", help="ringkasan berkas pcapng, mis. 'bukti protokol komunikasi.pcapng, 10.847 paket'")
    a = ap.parse_args()
    run = os.path.abspath(a.run); an = os.path.join(run, "analysis")
    out = a.out or os.path.join(run, "laporan.docx")
    env = json.load(open(os.path.join(run, "environment.json"), encoding="utf-8"))
    prm = env["parameter"]; kel = json.load(open(a.kelompok, encoding="utf-8"))
    S = pd.read_csv(os.path.join(an, "summary_runs.csv"))
    PM = pd.read_csv(os.path.join(an, "per_minute.csv"))
    RT = pd.read_csv(os.path.join(an, "tabel_rate_vs_artikel.csv")) if os.path.exists(os.path.join(an, "tabel_rate_vs_artikel.csv")) else pd.DataFrame()
    arch = os.path.join(an, "fig_arsitektur.png"); arch_figure(arch)
    M = S[S.scenario == "matrix"]; Mm = M[M.direction == "m2c"].sort_values("rep"); Mc = M[M.direction == "c2m"].sort_values("rep")
    draft = prm["minutes"] < 10 or prm["matrix_reps"] < 10
    r = R()

    # ---- Judul
    t = r.d.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    x = t.add_run("LAPORAN TEKNIS PROYEK KELOMPOK\n" + kel["judul"]); x.bold = True; x.font.size = Pt(14)
    nk = str(kel.get("kelompok", "")).strip()
    r.p(f"Mata kuliah {kel['mata_kuliah']}" + (f" · Kelompok {nk}" if nk and not nk.startswith("[") else ""), align=WD_ALIGN_PARAGRAPH.CENTER)
    r.p("; ".join(f"{m['nama']} ({m['nim']})" for m in kel["anggota"]), align=WD_ALIGN_PARAGRAPH.CENTER, size=9.5)
    if draft:
        r.p(f"[DRAF] Uji singkat: {prm['matrix_reps']} pengulangan × {str(prm['minutes']).replace('.', ',')} menit pada {os_name(env['os'])}. Ganti dengan hasil run final (10 pengulangan × 10 menit) sebelum dikumpulkan.", italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=9)

    # ---- 1
    r.h("1. Latar Belakang dan Tujuan")
    r.p("Perangkat IoT memakai protokol yang berbeda. **MQTT** bekerja dengan pola *publish/subscribe* lewat sebuah *broker* di atas TCP "
        "(port 1883); pesan didorong ke semua pelanggan topik. **CoAP** bekerja dengan pola *request/response* mirip HTTP di atas UDP "
        "(port 5683); klien harus meminta (GET) atau mengirim (POST) ke sebuah resource, dan server hanya menyimpan nilai terakhir resource itu. "
        "Dua pola ini tidak saling mengerti, sehingga dibutuhkan *conversion server* yang menjembatani keduanya.")
    r.p("Proyek ini mereplikasi percobaan pada artikel acuan di bawah (server konversi MQTT–CoAP) dengan implementasi Python. Tujuannya: "
        "(1) membangun server konversi dua arah, yaitu MQTT→CoAP (R1) dan CoAP→MQTT (R2); (2) mengukur tingkat keberhasilan konversi, "
        "delay konversi, delay ujung ke ujung, *conversion loss*, serta CPU dan memori; (3) membandingkan hasilnya dengan artikel dan "
        "menjelaskan penyebab perbedaannya.")

    # ---- 2
    r.h("2. Arsitektur dan Alur Kerja")
    r.fig(arch, 15.5, "Arsitektur sistem. Conversion server adalah klien bagi broker MQTT dan CoAP server; ia tidak membuka port sendiri.")
    r.table(["Komponen", "Alamat : port", "Protokol", "Berkas"],
            [["MQTT broker (amqtt)", env["mqtt_broker"].replace("/tcp", ""), "TCP", "broker.py"],
             ["CoAP server (aiocoap)", env["coap_server"].replace("/udp", ""), "UDP", "coap_server.py"],
             ["Conversion server", "klien ke kedua server", "TCP+UDP", "conversion_server.py"],
             ["MQTT publisher / subscriber", "klien ke broker", "TCP", "mqtt_publisher.py, mqtt_subscriber.py"],
             ["CoAP POST / GET client", "klien ke CoAP server", "UDP", "coap_post_client.py, coap_get_client.py"]],
            "Alamat dan port komponen (ubah lewat variabel lingkungan bila dijalankan di beberapa laptop).", [4.3, 4.6, 1.8, 5.4])
    r.p("**R1 (MQTT→CoAP).** Publisher mengirim pesan JSON ber-ID unik ke topik *sister/m2c*. Conversion server berlangganan topik itu, "
        "memvalidasi pesan, lalu mengirimkannya sebagai CoAP POST ke resource */m2c*; server CoAP menyimpannya sebagai nilai terakhir dan "
        "membalas 2.04. Sebuah klien GET membaca resource tersebut untuk membuktikan data sampai dengan hash yang sama.")
    r.p("**R2 (CoAP→MQTT).** CoAP tidak punya mekanisme *push*, jadi conversion server melakukan *polling* GET ke resource */c2m* tiap "
        f"{fmt(prm['poll_interval'],1)} detik. Bila pesan yang terbaca belum pernah diteruskan, pesan dipublikasikan ke topik MQTT *sister/c2m* "
        "(QoS 1) dan diterima subscriber tujuan.")
    r.p("**Mekanisme pendukung.** (a) *Deduplikasi*: server menyimpan `last_id` dan himpunan ID yang pernah diproses sehingga polling berulang pada nilai "
        "yang sama tidak menghasilkan publikasi ganda. (b) *Pencegahan loop*: setiap pesan membawa `origin` dan `hops`; pesan yang sudah pernah "
        "dikonversi dibuang (`drop_loop`) agar tidak berputar MQTT→CoAP→MQTT tanpa henti. (c) *Validasi*: pesan tanpa field wajib atau JSON "
        "rusak ditolak dan dicatat. (d) *Logging* CSV tiap peristiwa (kirim, terima, mulai/selesai konversi, error) dengan stempel waktu dan hash SHA-256 "
        "isi pesan; (e) pengukuran CPU/memori proses conversion server per detik memakai *psutil*.")

    # ---- 3
    r.h("3. Metode Pengujian")
    rep_txt = f"{prm['matrix_reps']} pengulangan × {str(prm['minutes']).replace('.0', '').replace('.', ',')} menit"
    r.p(f"**Lingkungan.** Data utama laporan berasal dari satu laptop: {os_name(env['os'])}; {env['cpu_model']} ({env['cpu_logical_core']} core logis), RAM {env['ram']}; Python {env['python']}; "
        + ", ".join(f"{k} {v}" for k, v in env["library"].items()) + ". Semua komponen berjalan pada satu mesin lewat loopback. Tiga laptop lain menjalankan percobaan yang sama sebagai pembanding (Bagian 5).")
    r.p(f"**Skenario A (matriks 4.1):** {rep_txt} untuk dua arah yang berjalan bersamaan. Kami menafsirkan \"peningkatan jumlah paket per pengulangan 10×\" "
        f"sebagai kenaikan laju sebesar {prm['matrix_step']} pesan/menit per pengulangan (pengulangan ke-*k* = {prm['matrix_step']}·k pesan/menit). "
        f"**Skenario B (seperti artikel):** {prm['rate_count']} pesan dengan laju 10 dan 20 pesan/detik, {prm['rate_reps']} ulangan. "
        f"Ukuran payload {prm['payload_bytes']} byte (artikel: 200 KB).")
    r.p("**Metrik.** *Keberhasilan konversi* = pesan diterima tujuan / pesan terkirim. *Conversion loss* = 100% − keberhasilan. *Delay konversi* = waktu "
        "konversi selesai − waktu server menerima pesan (teks PDF tertulis terbalik; kami memakai selisih positif). *Delay ujung ke ujung* = waktu tujuan "
        "menerima − waktu sumber mengirim (satu mesin, jam sama, sehingga tidak ada selisih jam). *CPU* = persentase satu core pada proses conversion server. "
        "*Integritas* = hash isi di tujuan sama dengan hash di sumber. *RTT CoAP* = selang waktu permintaan POST sampai balasan 2.04 diterima (diukur conversion server pada MQTT→CoAP dan klien CoAP sumber pada CoAP→MQTT).")
    cap = next((p for p in (os.path.join(run, "capture.pcap.txt"), os.path.join(os.path.dirname(run), "capture.pcap.txt")) if os.path.exists(p)), None)
    imgs = [x for x in a.bukti if os.path.exists(x)]
    if imgs:
        info = f" ({a.pcap_info})" if a.pcap_info else ""
        g0 = r.fn + 1                    # nomor gambar bukti pertama
        r.p("**Bukti konektivitas.** Semua komponen berjalan pada satu mesin (127.0.0.1), jadi lalu lintas direkam pada antarmuka loopback dengan Wireshark"
            f"{info}, memakai filter `tcp.port == 1883 || udp.port == 5683`. Gambar {g0} memperlihatkan lalu lintas MQTT (TCP 1883: Publish dan Publish Ack) "
            "yang bergantian dengan CoAP (UDP 5683: POST ke /m2c dan /c2m beserta ACK). Pesan sekitar 1,2 KB terkirim sebagai dua blok CoAP "
            "(Block #0 dengan balasan 2.31 Continue, lalu Block #1 dengan balasan 2.04 Changed). Tiap Publish MQTT tampak dua kali karena melewati "
            f"dua koneksi TCP: dari publisher ke broker, lalu dari broker ke conversion server. Gambar {g0 + 1} menunjukkan isi satu paket CoAP POST ke port 5683 yang membawa "
            f"JSON dengan ID pesan asli. Gambar {g0 + 2} menyaring CoAP GET ke /c2m dan Publish MQTT pada topik sister/c2m, yaitu arah CoAP ke MQTT: "
            "conversion server melakukan GET tiap detik lalu mempublikasikan hasilnya.")
        caps = ["Lalu lintas MQTT (TCP 1883) dan CoAP (UDP 5683) pada loopback.",
                "Detail satu paket CoAP POST ke port 5683 (UDP) dengan isi JSON pesan.",
                "Arah CoAP ke MQTT: CoAP GET /c2m dan MQTT Publish pada topik sister/c2m."]
        widths = [15.5, 9.0, 15.5]
        for img, cp, w in zip(imgs, caps, widths):
            r.fig(img, w, cp)
    elif cap:
        r.p("**Bukti konektivitas.** Packet capture dengan scapy: " + "; ".join(l for l in open(cap, encoding="utf-8").read().splitlines() if l) + ".")
    else:
        r.p("**Bukti konektivitas.** [TAMBAHKAN: tangkapan layar packet capture (Wireshark atau capture.py) yang menunjukkan lalu lintas TCP 1883 (MQTT) dan UDP 5683 (CoAP), serta hasil netstat.]")

    # ---- 4 hasil
    r.h("4. Hasil")
    hdr = ["Ulang", "Pesan/mnt", "Kirim", "Terima M→C", "Sukses M→C (%)", "Terima C→M", "Sukses C→M (%)"]
    rows = []
    for (_, a1), (_, b1) in zip(Mm.iterrows(), Mc.iterrows()):
        rows.append([int(a1.rep), int(a1.rate_per_min), int(a1.n_sent), int(a1.n_received), fmt(a1.success_pct, 1),
                     int(b1.n_received), fmt(b1.success_pct, 1)])
    if rows:
        rows.append(["Rerata", "", "", "", fmt(Mm.success_pct.mean(), 1), "", fmt(Mc.success_pct.mean(), 1)])
    r.table(hdr, rows, "Keberhasilan konversi per pengulangan (skenario A). M→C = MQTT ke CoAP, C→M = CoAP ke MQTT.", [1.4, 2.0, 1.6, 2.4, 3.0, 2.4, 3.0])

    hdr2 = ["Ulang", "Delay e2e M→C (ms)", "Delay konv. M→C (ms)", "CPU M→C (%)", "Delay e2e C→M (ms)", "Delay konv. C→M (ms)", "CPU C→M (%)"]
    rows2 = [[int(a1.rep), ms(a1.e2e_mean_s), ms(a1.conv_mean_s, 2), fmt(a1.cpu_mean), ms(b1.e2e_mean_s), ms(b1.conv_mean_s, 2), fmt(b1.cpu_mean)]
             for (_, a1), (_, b1) in zip(Mm.iterrows(), Mc.iterrows())]
    r.table(hdr2, rows2, "Rata-rata delay dan CPU per pengulangan (skenario A).", [1.3, 2.5, 2.5, 2.0, 2.5, 2.5, 2.0])

    figs = {k: os.path.join(an, f"fig_matrix_{k}_{d}.png") for k in ("e2e", "conv", "cpu") for d in ("m2c", "c2m")}
    if os.path.exists(figs["e2e_m2c"] if False else os.path.join(an, "fig_matrix_e2e_m2c.png")):
        r.fig_grid([(os.path.join(an, f"fig_matrix_{k}_m2c.png"), os.path.join(an, f"fig_matrix_{k}_c2m.png")) for k in ("e2e", "conv", "cpu")], 7.8,
                   "Delay ujung ke ujung, delay konversi, dan CPU per menit untuk tiap pengulangan (kiri: MQTT→CoAP, kanan: CoAP→MQTT).")
    loss_no = None
    pl = os.path.join(an, "fig_matrix_loss_c2m.png")
    if os.path.exists(pl):
        r.fig(pl, 9.5, "Conversion loss CoAP→MQTT terukur dibanding model polling.")
        loss_no = r.fn
    if not RT.empty:
        rows3 = []
        for _, q in RT.sort_values(["direction", "rate_per_s"], ascending=[False, True]).iterrows():
            rows3.append(["M→C" if q.direction == "m2c" else "C→M", int(q.rate_per_s), f"{fmt(q.n_received, 0)}/{fmt(q.n_sent, 0)}", fmt(q.loss_pct, 1),
                          fmt(q.e2e_mean_s, 3), fmt(q.rtt_mean_s, 3), fmt(q.artikel_delay_s, 3), fmt(q.artikel_rtt_s, 3), fmt(q.artikel_loss_pct, 1)])
        r.table(["Arah", "Pesan/ dtk", "Terima/ Kirim", "Loss kami (%)", "Delay e2e kami (s)", "RTT kami (s)", "Delay artikel (s)", "RTT artikel (s)", "Loss artikel (%)"],
                rows3, f"Skenario B dan perbandingan dengan artikel (rerata {prm['rate_reps']} ulangan). M→C = MQTT ke CoAP, C→M = CoAP ke MQTT.",
                [1.2, 1.4, 1.9, 1.8, 2.0, 1.8, 2.0, 1.9, 1.9], size=8)
        pr = os.path.join(an, "fig_rate_tests.png")
        if os.path.exists(pr):
            r.fig(pr, 14.5, "Perbandingan loss, delay, dan CPU pada 10 dan 20 pesan/detik.")

    # ---- perbandingan antar laptop (opsional)
    if a.gabungan and os.path.exists(os.path.join(a.gabungan, "tabel_antar_laptop.csv")):
        G = pd.read_csv(os.path.join(a.gabungan, "tabel_antar_laptop.csv"))
        r.h("5. Perbandingan Antar Laptop")
        r.p(f"Eksperimen yang sama dijalankan pada {len(G)} laptop, masing-masing menjalankan seluruh komponen pada mesinnya sendiri. "
            "Perbandingan ini menunjukkan pengaruh spesifikasi komputer terhadap hasil, sesuai arahan tugas.")
        r.table(["Laptop", "CPU / RAM", "Sukses M→C (%)", "Sukses C→M (%)", "e2e M→C (ms)", "e2e C→M (ms)", "CPU M→C (%)", "CPU C→M (%)"],
                [[g.laptop, f"{g.cpu}; {g.core} core; {g.ram}", fmt(g.sukses_m2c_pct, 1), fmt(g.sukses_c2m_pct, 1), fmt(g.e2e_m2c_ms), fmt(g.e2e_c2m_ms, 1),
                  fmt(g.cpu_m2c_pct), fmt(g.cpu_c2m_pct)] for g in G.itertuples()],
                "Ringkasan hasil skenario A pada tiap laptop.", [1.6, 4.4, 1.5, 1.5, 1.5, 1.6, 1.5, 1.5], size=8)
        fg = os.path.join(a.gabungan, "fig_antar_laptop.png")
        if os.path.exists(fg):
            r.fig(fg, 16, "Keberhasilan CoAP→MQTT terhadap laju kirim, serta delay dan CPU rerata tiap laptop.")
        spread = G.loss_c2m_10dtk_pct.max() - G.loss_c2m_10dtk_pct.min() if G.loss_c2m_10dtk_pct.notna().all() else float("nan")
        r.p(f"Pola yang sama muncul di semua laptop: MQTT→CoAP rata-rata {fmt(G.sukses_m2c_pct.mean(),1)}% berhasil, sedangkan loss CoAP→MQTT bergantung pada laju kirim, "
            f"dengan selisih loss antar laptop pada 10 pesan/dtk hanya {fmt(spread,1)} poin persentase. Loss ini ditentukan desain polling, bukan kecepatan CPU. "
            f"Perbedaan antar laptop terutama tampak pada CPU (rentang {fmt(G.cpu_m2c_pct.min())}–{fmt(G.cpu_m2c_pct.max())}% untuk MQTT→CoAP) dan delay ujung ke ujung "
            f"({fmt(G.e2e_m2c_ms.min())}–{fmt(G.e2e_m2c_ms.max())} ms), yang mengikuti spesifikasi dan beban latar belakang tiap mesin.")

        cat = kel.get("catatan_pelaksanaan") or []
        if cat:
            r.p("**Catatan pelaksanaan.**")
            r.bullets(cat)

    # ---- analisis
    nomor = 6 if (a.gabungan and os.path.exists(os.path.join(a.gabungan, "tabel_antar_laptop.csv"))) else 5
    r.h(f"{nomor}. Analisis")
    ana = []
    if len(Mm):
        ana.append(f"**MQTT→CoAP stabil.** Seluruh {int(Mm.n_sent.sum())} pesan skenario A terkirim dan {int(Mm.n_received.sum())} sampai di CoAP server "
                   f"(keberhasilan rerata {fmt(Mm.success_pct.mean(),2)}%). Delay ujung ke ujung rerata {ms(Mm.e2e_mean_s.mean())} ms dan delay konversi {ms(Mm.conv_mean_s.mean(),2)} ms. "
                   "Karena CoAP POST cukup sekali per pesan dan server CoAP menyimpan nilai terakhir, tidak ada pesan yang hilang selama laju tidak melampaui kemampuan satu pekerja konversi.")
    if len(Mc):
        T = prm["poll_interval"]
        low = Mc[Mc.rate_per_s * T <= 1.0 + 1e-9]; high = Mc[Mc.rate_per_s * T > 1.0 + 1e-9]
        txt = (f"**CoAP→MQTT bergantung pada polling.** Pada laju sampai 1 pesan/dtk (pengulangan 1–{int(low.rep.max()) if len(low) else 0}) keberhasilan rerata "
               f"{fmt(low.success_pct.mean(),2)}%, karena tiap pesan sempat terbaca sebelum pesan berikutnya menimpanya. ")
        if len(high):
            dev = (high.loss_pct - high.loss_model_pct).abs().max()
            txt += (f"Begitu laju melewati 1 pesan/dtk (pengulangan {int(high.rep.min())}–{int(high.rep.max())}), loss muncul: {fmt(high.loss_pct.min(),1)}% sampai {fmt(high.loss_pct.max(),1)}%. "
                    f"Nilai ini mengikuti model 1 − 1/(laju·T) dengan selisih terbesar {fmt(dev,2)} poin persentase" + (f" (Gambar {loss_no})" if loss_no else "") + ", "
                    "yang berarti penyebabnya adalah desain polling dan state tunggal CoAP, bukan kegagalan jaringan. ")
        txt += (f"Delay ujung ke ujung rerata {ms(Mc.e2e_mean_s.mean())} ms, didominasi waktu tunggu polling (rerata {ms(Mc.poll_wait_mean_s.mean())} ms), "
                f"bukan waktu konversi ({ms(Mc.conv_mean_s.mean(),2)} ms).")
        ana.append(txt)
    if not RT.empty:
        c10 = RT[(RT.direction == "c2m") & (RT.rate_per_s == 10)]; c20 = RT[(RT.direction == "c2m") & (RT.rate_per_s == 20)]
        if len(c10) and len(c20):
            ana.append(f"**Loss CoAP→MQTT pada laju tinggi.** Dengan polling {fmt(prm['poll_interval'],0)} dtk dan server yang hanya menyimpan nilai terakhir, hanya sekitar 1 dari tiap (laju × T) pesan terbaca; "
                       f"model 1 − 1/(laju·T) memberi 90% (10 pesan/dtk) dan 95% (20 pesan/dtk). Hasil terukur {fmt(c10.loss_pct.iloc[0],1)}% dan {fmt(c20.loss_pct.iloc[0],1)}%, "
                       f"sejalan dengan artikel ({fmt(c10.artikel_loss_pct.iloc[0],1)}% dan {fmt(c20.artikel_loss_pct.iloc[0],1)}%). Jadi loss bersumber dari desain (polling dan state tunggal), bukan dari kegagalan jaringan.")
        m10 = RT[(RT.direction == "m2c") & (RT.rate_per_s == 10)]
        if len(c10):
            ana.append(f"**Delay CoAP→MQTT tampak kecil pada laju tinggi.** Pada 10 pesan/dtk delay ujung ke ujung hanya {fmt(c10.e2e_mean_s.iloc[0], 3)} detik, lebih kecil daripada pada laju rendah ({fmt(Mc.e2e_mean_s.mean(), 3)} detik), "
                       "padahal sebagian besar pesan hilang. Ini efek seleksi: delay hanya dihitung dari pesan yang sampai, yaitu pesan terakhir sebelum tiap polling, sehingga waktu tunggunya pendek. Delay rendah di sini tidak berarti sistem lebih baik.")
        if len(m10):
            ana.append(f"**Perbedaan dengan artikel.** Artikel melaporkan delay sekitar 52 detik pada MQTT→CoAP, sedangkan kami {fmt(m10.e2e_mean_s.iloc[0], 3)} detik. Kami tidak menguji penyebabnya satu per satu; faktor yang relevan menurut dokumen tugas: "
                       f"(1) *ukuran payload*: artikel 200 KB (banyak blok CoAP per pesan), kami {prm['payload_bytes']} byte. (2) *mekanisme queue*: conversion server memproses pesan berurutan, sehingga bila waktu proses per pesan melebihi selang kirim, antrean menumpuk dan delay naik; pada payload kecil antrean tidak terbentuk. "
                       f"(3) *spesifikasi komputer*: artikel memakai Raspberry Pi dan ESP8266 menurut dokumen tugas, kami {env['cpu_model']} dengan {env['cpu_logical_core']} core logis. "
                       "(4) *definisi timestamp*: kami memakai waktu aplikasi pada satu jam; pada tabel artikel delay dan RTT MQTT→CoAP hampir sama (52,43 dan 52,9 detik), sedangkan pada CoAP→MQTT delay (0,18 detik) lebih besar daripada RTT (0,1 detik), "
                       "sehingga definisi delay di artikel tampaknya tidak identik dengan definisi di tugas (kami tidak dapat memastikannya). "
                       "(5) *interval polling*: hanya berlaku pada CoAP→MQTT dan menjelaskan loss serta delay yang dibahas di atas. Dengan `--payload-bytes 204800` percobaan dapat diulang pada ukuran artikel untuk menguji faktor (1) dan (2).")
    if len(Mm) >= 3 and Mm.cpu_mean.nunique() > 1:
        cc = Mm.rate_per_min.corr(Mm.cpu_mean)
        tren = (f"cenderung naik seiring laju (korelasi {fmt(cc, 2)}), meski tidak mulus" if cc > 0.5
                else "tidak menunjukkan tren yang jelas terhadap laju")
    else:
        tren = "belum dapat dinilai trennya (data terlalu sedikit)"
    ana.append(f"**Sumber daya.** CPU conversion server rata-rata {fmt(M.cpu_mean.mean(),2)}% dari satu core (puncak {fmt(M.cpu_peak.max(),1)}%, persentil ke-95 rata-rata {fmt(M.cpu_p95.mean(),2)}%), memori sekitar {fmt(M.rss_mean_mb.mean(),0)} MB; "
               f"beban {tren}, dan jauh dari jenuh pada rentang uji. Integritas isi pesan " + fmt(S.integrity_pct.mean(), 1) + "% (hash sumber = hash tujuan).")
    for x in ana:
        r.p(x)

    r.h(f"{nomor+1}. Keterbatasan")
    lim = ["Seluruh komponen berjalan di satu mesin (loopback); latensi jaringan nyata, kehilangan paket UDP, dan selisih jam antarperangkat tidak teruji.",
           "Broker amqtt adalah implementasi Python murni; broker lain (Mosquitto) dapat menghasilkan angka berbeda.",
           f"Payload {prm['payload_bytes']} byte, bukan 200 KB seperti artikel; hasil delay MQTT→CoAP tidak setara langsung dengan artikel.",
           "Tafsir kolom matriks 4.1 ('10×') adalah asumsi kami (kenaikan 10 pesan/menit per pengulangan)."]
    if draft:
        lim.append(f"Data pada versi ini adalah DRAF (uji singkat: {prm['matrix_reps']} pengulangan × {str(prm['minutes']).replace('.', ',')} menit); angka final harus berasal dari run penuh 10 × 10 menit.")
    r.bullets(lim)

    r.h(f"{nomor+2}. Kesimpulan")
    r.p("Server konversi dua arah berhasil dibangun dan teruji. Konversi MQTT→CoAP andal dan cepat pada beban uji, sedangkan CoAP→MQTT sangat dipengaruhi interval polling: "
        "pada laju di atas 1 pesan/detik sebagian besar pesan tidak sempat terbaca. "
        + ("Pola ini sama pada keempat laptop yang diuji; yang berbeda hanya delay dan CPU. " if (a.gabungan and os.path.exists(os.path.join(a.gabungan, "tabel_antar_laptop.csv"))) else "")
        + "Perbaikan yang layak: CoAP Observe (RFC 7641) atau antrean di sisi CoAP server, "
        "polling lebih rapat, serta penyimpanan beberapa pesan terakhir.")

    r.h(f"{nomor+3}. Pembagian Kontribusi Anggota")
    r.table(["Nama", "NIM", "Kontribusi"], [[m["nama"], m["nim"], m["kontribusi"]] for m in kel["anggota"]],
            "Kontribusi tiap anggota.", [4.2, 3.2, 9.0], size=9)
    r.h("Referensi", 2)
    r.p("[1] F. D. S. Sumadi, A. E. Minarno, L. Syafa'ah, dan M. Irfan, \"Enabling seamless communication over several IoT messaging protocols in OpenFlow network,\" "
        "TELKOMNIKA, vol. 19, no. 5, hlm. 1544–1552, 2021, doi: 10.12928/TELKOMNIKA.v19i5.20412. "
        "[2] RFC 7252, The Constrained Application Protocol (CoAP). [3] OASIS MQTT Version 3.1.1/5.0. [4] RFC 7641, Observing Resources in CoAP.", size=9)
    r.d.save(out)
    print("[report] ->", out)


if __name__ == "__main__":
    main()
