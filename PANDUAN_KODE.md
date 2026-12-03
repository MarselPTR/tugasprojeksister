# Panduan Memahami Kode (untuk verifikasi individu)

Tiap anggota harus bisa menjelaskan SEMUA bagian ini dengan bahasa sendiri. Dosen dapat menunjuk satu berkas
dan meminta Anda menjelaskan baris demi baris, atau meminta Anda mengubah satu parameter secara langsung.

## 1. Gambaran dalam satu paragraf
Ada dua protokol IoT. **MQTT**: pengirim *publish* ke *broker*, penerima *subscribe*; data **didorong** ke penerima (TCP 1883).
**CoAP**: klien mengirim *request* ke server (GET/POST) lewat UDP 5683; server hanya menyimpan **nilai terakhir**.
*Conversion server* kami menyambungkan keduanya. R1 (m2c): ia subscribe ke broker lalu mem-POST ke CoAP. R2 (c2m): karena CoAP tidak
mendorong data, ia **polling** GET tiap 1 detik lalu mem-publish ke MQTT.

## 2. Peta berkas
| Berkas | Peran | Hal yang harus bisa dijelaskan |
|---|---|---|
| `config.py` | Alamat, port, topik, interval polling, payload default | Mengapa `_ensure_coap_transport()` ada (mesin tanpa IPv6) |
| `common.py` | Format pesan, hash, validasi, log CSV | Isi pesan: `id, sequence, sent_ts, source, origin, hops, payload`; `sha()` untuk bukti integritas; `EventLog` thread-safe |
| `broker.py` | Menjalankan broker MQTT (amqtt) di 1883 | Anonymous diizinkan; log ke berkas |
| `coap_server.py` | Dua resource `/m2c` dan `/c2m`; POST = simpan nilai terakhir, GET = baca, DELETE = reset | Mengapa hanya nilai terakhir (sifat CoAP) → sumber loss R2 |
| `mqtt_publisher.py` / `mqtt_subscriber.py` | Sumber R1 / tujuan R2 | Pengiriman dengan jadwal tetap (`--rate`), pencatatan `sent` / `received` |
| `coap_post_client.py` / `coap_get_client.py` | Sumber R2 / pembaca bukti R1 | POST dengan RTT (`ack`), GET berkala |
| `conversion_server.py` | **Inti** | lihat bagian 3 |
| `run_experiment.py` | Menjalankan semua skenario otomatis | Alur satu job (lihat bagian 4) |
| `analyze.py` | Menghitung metrik, tabel, grafik | Definisi metrik (bagian 5) |
| `make_report.py`, `make_slides.py` | Membuat laporan dan slide dari data | – |

## 3. conversion_server.py langkah demi langkah
**R1 `run_m2c`**
1. Buat klien CoAP (aiocoap) dan klien MQTT (paho). Saat terhubung, subscribe ke topik `sister/m2c` (QoS 1).
2. `on_message` berjalan di thread paho → mencatat waktu terima **segera** (`now()`), lalu memasukkan ke antrean asyncio.
3. Loop utama mengambil dari antrean: `json.loads` → `validate_message` (field wajib ada?). Tidak valid → log `drop_invalid`.
4. **Pencegah loop**: pesan harus `origin == "mqtt"` dan `hops < 1`; jika tidak → `drop_loop`.
5. **Deduplikasi**: ID sudah ada di `seen` → `drop_duplicate`.
6. `hops += 1`, kirim CoAP **POST** ke `/m2c`, catat `convert_start` sebelum dan `convert_end` sesudah balasan 2.04.
**R2 `run_c2m`**
1. Jadwal tetap: tiap `interval` detik (`next_tick += interval`, bukan `sleep` sederhana, agar tidak drift) kirim CoAP **GET** `/c2m`.
2. 4.04 (belum ada data) → log `poll`. 2.05 → parse + validasi; cek loop (`origin == "coap"`).
3. **last_id / seen**: bila ID sama dengan yang terakhir diproses → `skip` (polling berulang pada nilai yang sama tidak boleh dipublikasi dua kali).
4. Bila baru → `hops += 1`, **publish** ke `sister/c2m` dan `wait_for_publish` agar `convert_end` valid.
**CPU/memori**: `start_cpu_sampler` membaca `psutil.Process()` tiap 1 dtk (100 = satu core penuh).

## 4. Alur satu job di run_experiment.py
reset resource CoAP (DELETE) → jalankan conversion server + proses tujuan → tunggu berkas *ready* → jalankan sumber (kirim `count` pesan pada laju tertentu)
→ tunggu `--drain` detik → hentikan proses → simpan log. Dua arah pada pengulangan yang sama dijalankan **bersamaan** (kecuali `--sequential`).

## 5. Metrik (rumus)
- Keberhasilan = diterima tujuan / dikirim sumber × 100 %; loss = 100 % − keberhasilan.
- Delay konversi = `convert_end − received` (selisih positif; teks PDF tertulis terbalik).
- Delay ujung ke ujung = waktu tujuan menerima − `sent_ts` sumber.
- Model loss R2: polling tiap T detik hanya membaca pesan terakhir → loss ≈ 1 − 1/(laju·T) bila laju·T > 1 (10/dtk → 90 %, 20/dtk → 95 %).

## 6. Pertanyaan yang mungkin ditanyakan (siapkan jawaban)
1. Mengapa R2 butuh polling? — CoAP berbasis request/response, server tidak mendorong data (tanpa Observe).
2. Mengapa loss R2 tinggi di 10 dan 20 pesan/detik? — server CoAP menyimpan satu nilai; antar polling (1 dtk) 10–20 pesan menimpa satu sama lain.
3. Apa fungsi `origin` dan `hops`? — mencegah pesan yang sudah dikonversi dikonversi lagi (loop).
4. Apa bedanya delay konversi dan delay ujung ke ujung? — yang pertama hanya di dalam server konversi; yang kedua dari sumber sampai tujuan (termasuk menunggu polling).
5. Mengapa artikel mendapat delay ±52 dtk pada MQTT→CoAP, sedangkan kita milidetik? — payload 200 KB (banyak blok CoAP) + laju tinggi → antrean; kita memakai payload 1 KB. Dengan `--payload-bytes 204800` dapat direplikasi.
6. Bagaimana membuktikan data tidak rusak? — hash SHA-256 isi di sumber vs di tujuan (`integrity_pct`).
7. Apa yang terjadi jika broker mati? — paho mencoba reconnect; pesan pada jeda itu hilang (batasan, tidak ditangani khusus).
8. Bagaimana memperbaiki R2? — CoAP Observe (RFC 7641), polling lebih rapat, atau CoAP server menyimpan antrean.
9. Apa asumsi matriks "10×"? — laju naik 10 pesan/menit per pengulangan (lihat README). Bila dosen menafsirkan lain, ubah `--matrix-step`.
