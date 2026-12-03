"""Satu perintah untuk eksperimen final: jalankan eksperimen -> analisis -> laporan -> slide.

    python jalankan_semua.py                    # penuh (±2 jam)
    python jalankan_semua.py --minutes 1        # versi ringkas untuk uji coba
Hasil: results/<nama>/ (log mentah, analysis/, laporan.docx, slide.pptx)
"""
import argparse
import subprocess
import sys

ap = argparse.ArgumentParser()
ap.add_argument("--out", default="results/final")
ap.add_argument("--minutes", default="10")
ap.add_argument("--matrix-reps", default="10")
ap.add_argument("--rate-reps", default="3")
ap.add_argument("--payload-bytes", default="1024")
a = ap.parse_args()

steps = [
    [sys.executable, "run_experiment.py", "--out", a.out, "--minutes", a.minutes, "--matrix-reps", a.matrix_reps,
     "--rate-reps", a.rate_reps, "--payload-bytes", a.payload_bytes],
    [sys.executable, "analyze.py", "--run", a.out],
    [sys.executable, "make_report.py", "--run", a.out],
    [sys.executable, "make_slides.py", "--run", a.out],
]
for s in steps:
    print(">>", " ".join(s), flush=True)
    subprocess.run(s, check=True)
print("Selesai. Buka", a.out + "/laporan.docx dan", a.out + "/slide.pptx; isi kontribusi di kelompok.json lalu jalankan make_report.py lagi.")
