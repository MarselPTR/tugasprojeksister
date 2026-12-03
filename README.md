# Replikasi Server Konversi MQTT ⇄ CoAP

Proyek kelompok mata kuliah Sistem Terdistribusi (Marsel Putra Nugraha, Celvin Saputra, Raditya Tantra Arinanta, Erik Putra Hernanda).
Sebuah *conversion server* menjembatani dua protokol IoT:

| Arah | Sumber | Tujuan | Cara kerja server konversi |
|------|--------|--------|----------------------------|
| **R1 / m2c** | MQTT publisher | CoAP server | subscribe topik `sister/m2c` ke broker, lalu `POST` ke `coap://…/m2c` |
| **R2 / c2m** | CoAP client (POST) | MQTT subscriber | `GET` resource `c2m` setiap 1 detik, lalu publish ke topik `sister/c2m` |

## Alamat dan port

| Komponen | Alamat | Protokol |
|----------|--------|----------|
| MQTT broker (amqtt) | `127.0.0.1:1883` | TCP |
| CoAP server (aiocoap) | `127.0.0.1:5683` | UDP |
| Conversion server | tidak membuka port (hanya klien ke broker dan CoAP server) | – |

Semua alamat dapat diganti lewat variabel lingkungan `MQTT_HOST`, `MQTT_PORT`, `COAP_HOST`, `COAP_PORT`
(lihat `config.py`) bila komponen dijalankan di beberapa laptop. Isi alamat IP/port yang benar-benar dipakai
ke Tabel 1 laporan.

## Instalasi

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
Python 3.11+ (diuji pada 3.13).

## Windows / macOS / Linux
Kode berjalan di ketiganya (Python 3.11+, disarankan 3.13). Pada Windows:
- Gunakan PowerShell/CMD biasa, tidak perlu WSL2. Aktifkan venv dengan `.venv\Scripts\activate`.
- Pengiriman sinyal berhenti memakai berkas penanda (otomatis, lihat `common.install_stop`), dan `config.py` memilih event loop yang cocok dengan aiocoap.
- Izinkan Python di Windows Firewall jika muncul pemberitahuan (hanya akses `127.0.0.1`).
- **Uji dulu 2 menit sebelum eksperimen penuh:** `python jalankan_semua.py --out results/coba --minutes 0.2 --matrix-reps 2 --rate-reps 1`.
- `capture.py` di Windows butuh Npcap dan terminal Administrator.
- Tiap proses diberi berkas penanda berhenti dengan nama unik (`SISTER_STOP_PATH`), karena launcher venv di Windows membuat PID proses berbeda dari PID yang dicatat. Berkas lama dibersihkan otomatis saat proses mulai.
- Jika ada satu job yang gagal (mis. hasilnya nol), ulangi hanya job itu: `python ulang_job.py --run results/final_<nama> --reps 9` (parameter dibaca dari `environment.json`; hasil lama dipindah ke `_job_gagal/`, lalu `analyze.py` dijalankan ulang).

## Menjalankan manual (untuk demo)

```bash
python broker.py                       # terminal 1
python coap_server.py                  # terminal 2
python conversion_server.py --direction both --log logs/conv.csv   # terminal 3
# R1: MQTT -> CoAP
python mqtt_publisher.py --tag demo --rate 1 --count 20 --log logs/pub.csv
python coap_get_client.py --resource m2c --log logs/get.csv        # lihat nilai terakhir di CoAP server
# R2: CoAP -> MQTT
python mqtt_subscriber.py --topic sister/c2m --log logs/sub.csv
python coap_post_client.py --tag demo --rate 1 --count 20 --log logs/post.csv
```
Opsi tiap skrip: `python <skrip>.py --help`.

## Eksperimen otomatis dan analisis

```bash
# Eksperimen penuh sesuai PDF: 10 pengulangan x 10 menit x 2 arah (bersamaan) + 10 dan 20 pesan/detik (200 pesan)
python run_experiment.py --out results/final          # ±2 jam; jangan menutup terminal / laptop jangan tidur
python analyze.py --run results/final                 # CSV ringkasan + grafik
python make_report.py --run results/final             # laporan .docx (isi angka otomatis)
python make_slides.py --run results/final             # slide .pptx
```
Atau satu perintah: `python jalankan_semua.py` (menjalankan keempat langkah di atas).

Opsi penting `run_experiment.py`:
`--minutes` (lama tiap pengulangan, default 10), `--matrix-reps` (10), `--matrix-step` (10 pesan/menit),
`--rate-tests` (`10,20`), `--rate-count` (200), `--rate-reps` (3), `--payload-bytes` (1024; isi 204800 untuk 200 KB),
`--sequential` (arah dijalankan bergantian, bukan bersamaan), `--skip-matrix`.

### Menjalankan di beberapa laptop (tiap laptop sistem lengkap sendiri)
1. Di tiap laptop: `python jalankan_semua.py --out results/final_<nama>` (nama = nama anggota, huruf kecil tanpa spasi).
2. Kumpulkan folder `results/final_<nama>` dari semua laptop ke satu komputer (mis. folder `hasil/`).
3. Gabungkan lalu buat laporan dari hasil laptop utama:
```bash
python gabung_hasil.py --runs marsel=hasil/final_marsel celvin=hasil/final_celvin raditya=hasil/final_raditya erik=hasil/final_erik --out results/gabungan
python make_report.py --run hasil/final_marsel --gabungan results/gabungan
```
Bagian "Perbandingan Antar Laptop" otomatis masuk laporan bila `--gabungan` diberikan. Pastikan semua laptop memakai parameter yang sama
(`--minutes`, `--matrix-reps`, `--payload-bytes`), dan tutup aplikasi lain selama run.

### Asumsi penting
1. **Matriks 4.1** – "peningkatan jumlah paket per pengulangan 10x" kami artikan: pengulangan ke-*k* memakai laju
   `10·k` pesan/menit (10, 20, …, 100), masing-masing berlangsung 10 menit. Ubah dengan `--matrix-step`.
2. **Payload** – default 1 KB agar eksperimen lancar; artikel memakai 200 KB. Gunakan `--payload-bytes 204800`
   untuk replikasi persis (block-wise transfer CoAP ditangani aiocoap). Selisih ini dicantumkan di laporan.
3. **Definisi delay konversi** = waktu konversi selesai − waktu server menerima (positif). Teks PDF tertulis terbalik.
4. **CPU** diukur dengan `psutil` pada proses conversion server; 100 % = satu core penuh.

## Isi repositori
```
*.py                 kode sumber dan skrip eksperimen
requirements.txt     dependensi
kelompok.json        data anggota dan pembagian kontribusi (dipakai make_report.py / make_slides.py)
results/final_<nama> hasil lengkap satu laptop (log mentah, CSV ringkasan, grafik)
results/final_marsel hasil utama yang dipakai di laporan
results/gabungan     perbandingan empat laptop (tabel_antar_laptop.csv, fig_antar_laptop.png)
bukti/               tangkapan layar eksperimen dan rekaman Wireshark (.pcapng)
```

## Struktur keluaran
```
results/<run>/
  manifest.json, environment.json      # daftar job dan spesifikasi mesin
  matrix/repXX_{m2c,c2m}/              # log mentah per job: source.csv, conv.csv, dest.csv, cpu.csv, verify.csv
  rate10/…, rate20/…
  analysis/
    summary_runs.csv                   # ringkasan per job
    per_minute.csv                     # ringkasan per menit
    tabel_keberhasilan_konversi.csv, tabel_conversion_loss.csv, tabel_rate_vs_artikel.csv
    data/messages_*.csv                # data mentah per pesan (ID, waktu kirim/terima/konversi, hash)
    fig_*.png                          # grafik
```

## Bukti paket (scapy)
`python capture.py --iface <iface> --seconds 60` (hak admin) menyimpan `.pcap` filter TCP 1883 / UDP 5683.

## Berkas kode
`config.py` (alamat, konstanta) · `common.py` (pesan, hash, log CSV) · `broker.py` · `coap_server.py` ·
`conversion_server.py` (inti) · `mqtt_publisher.py` · `mqtt_subscriber.py` · `coap_post_client.py` ·
`coap_get_client.py` · `run_experiment.py` · `analyze.py` · `make_report.py` · `make_slides.py` · `gabung_hasil.py` · `capture.py`
