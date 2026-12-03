"""Ulangi satu (atau beberapa) pengulangan matriks yang gagal, lalu sisipkan hasilnya ke folder hasil lama.

Contoh (Celvin, pengulangan ke-9 gagal):
  python ulang_job.py --run results/final_celvin --reps 9

Langkah: (1) jalankan ulang pengulangan itu (kedua arah bersamaan, parameter sama seperti run lama)
di folder sementara, (2) pindahkan folder job lama yang gagal ke <run>/_job_gagal/ (tidak dibuang),
(3) salin job baru ke tempatnya, perbarui manifest.json, (4) jalankan ulang analyze.py.
Parameter (menit, laju, ukuran payload, dst.) dibaca dari environment.json run lama."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="folder hasil lama, mis. results/final_celvin")
    ap.add_argument("--reps", required=True, help="nomor pengulangan matriks yang diulang, mis. 9 atau 3,9")
    a = ap.parse_args()

    run = os.path.abspath(a.run)
    env = json.load(open(os.path.join(run, "environment.json"), encoding="utf-8"))["parameter"]
    reps = [int(x) for x in a.reps.split(",") if x.strip()]
    tmp = run + "_ulang_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    cmd = [sys.executable, os.path.join(HERE, "run_experiment.py"), "--out", tmp,
           "--minutes", str(env["minutes"]), "--matrix-reps", str(env["matrix_reps"]),
           "--matrix-step", str(env["matrix_step"]), "--rate-tests", "",
           "--payload-bytes", str(env["payload_bytes"]), "--poll-interval", str(env["poll_interval"]),
           "--drain", str(env["drain"]), "--only-matrix-reps", ",".join(map(str, reps))]
    print(">>", " ".join(cmd), flush=True)
    if subprocess.run(cmd, cwd=HERE).returncode != 0:
        sys.exit("run ulang gagal; hasil lama tidak diubah")

    new_m = json.load(open(os.path.join(tmp, "manifest.json"), encoding="utf-8"))
    bad = [r["tag"] for r in new_m if r.get("gagal")]
    if bad:
        sys.exit(f"pengulangan masih gagal ({bad}); hasil lama tidak diubah")

    old_m = json.load(open(os.path.join(run, "manifest.json"), encoding="utf-8"))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    for r in new_m:
        rel = r["dir"].replace("\\", "/")            # mis. matrix/rep09/m2c
        src, dst = os.path.join(tmp, rel), os.path.join(run, rel)
        if os.path.isdir(dst):
            keep = os.path.join(run, "_job_gagal", f"{rel.replace('/', '_')}_{stamp}")
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            shutil.move(dst, keep)
            print(f"[ulang] job lama dipindah ke {os.path.relpath(keep, run)}")
        shutil.copytree(src, dst)
        r["diulang"] = True
        old_m = [o for o in old_m if not (o["scenario"] == r["scenario"] and o["rep"] == r["rep"]
                                          and o["direction"] == r["direction"])]
        old_m.append(r)
    # log CoAP server: buang baris job lama yang diulang (id pesannya berawalan tag yang sama), lalu tambahkan
    # baris run ulang. analyze.py membaca event 'stored' dari sini.
    prefixes = tuple(f"{r['direction']}-{r['scenario']}-r{r['rep']:02d}-" for r in new_m)
    path = os.path.join(run, "coap_server.csv")
    with open(path, encoding="utf-8", newline="") as f:
        lines = f.read().splitlines()
    keep = [lines[0]] + [ln for ln in lines[1:] if not any(f",{pf}" in ln for pf in prefixes)]
    with open(os.path.join(tmp, "coap_server.csv"), encoding="utf-8", newline="") as f:
        add = f.read().splitlines()[1:]
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\n".join(keep + add) + "\n")
    old_m.sort(key=lambda o: (o["scenario"], o["rep"], o["direction"]))
    json.dump(old_m, open(os.path.join(run, "manifest.json"), "w", encoding="utf-8"), indent=1)
    shutil.rmtree(tmp, ignore_errors=True)
    print("[ulang] manifest diperbarui; menjalankan analyze.py ...", flush=True)
    subprocess.run([sys.executable, os.path.join(HERE, "analyze.py"), "--run", run], cwd=HERE, check=True)
    print("Selesai. Folder hasil sudah diperbarui.")


if __name__ == "__main__":
    main()
