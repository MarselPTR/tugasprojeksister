"""Menggabungkan hasil dari beberapa laptop (tiap laptop menjalankan sistem lengkap sendiri).

Langkah: di tiap laptop jalankan eksperimen + analyze.py, kumpulkan folder hasilnya
(mis. results/final) ke satu komputer, lalu:

    python gabung_hasil.py --runs marsel=hasil/marsel celvin=hasil/celvin raditya=hasil/raditya erik=hasil/erik --out results/gabungan

Keluaran di --out: tabel_antar_laptop.csv dan fig_antar_laptop.png (dipakai make_report.py --gabungan).
"""
import argparse
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def load(name, path):
    run = os.path.abspath(path)
    env = json.load(open(os.path.join(run, "environment.json"), encoding="utf-8"))
    S = pd.read_csv(os.path.join(run, "analysis", "summary_runs.csv"))
    return name, env, S


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True, help="pasangan nama=folder_hasil (folder berisi environment.json dan analysis/)")
    ap.add_argument("--out", default="results/gabungan")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    runs = []
    for item in a.runs:
        if "=" not in item:
            raise SystemExit(f"format salah: {item!r}; gunakan nama=folder")
        runs.append(load(*item.split("=", 1)))

    mins = {n: e["parameter"]["minutes"] for n, e, _ in runs}
    if len(set(mins.values())) > 1:
        print("[peringatan] durasi per pengulangan berbeda antar laptop:", mins, "- perbandingan kurang setara")

    rows = []
    for n, env, S in runs:
        M = S[S.scenario == "matrix"]
        Mm, Mc = M[M.direction == "m2c"], M[M.direction == "c2m"]
        R = S[S.scenario.str.startswith("rate")]

        def rate(direction, r, col):
            s = R[(R.direction == direction) & (R.rate_per_s == r)]
            return s[col].mean() if len(s) else np.nan
        rows.append(dict(
            laptop=n, os=env["os"].split("-with")[0], cpu=env["cpu_model"], core=env["cpu_logical_core"], ram=env["ram"],
            python=env["python"], menit_per_ulangan=env["parameter"]["minutes"], payload_byte=env["parameter"]["payload_bytes"],
            sukses_m2c_pct=Mm.success_pct.mean(), sukses_c2m_pct=Mc.success_pct.mean(),
            e2e_m2c_ms=Mm.e2e_mean_s.mean() * 1000, e2e_c2m_ms=Mc.e2e_mean_s.mean() * 1000,
            konv_m2c_ms=Mm.conv_mean_s.mean() * 1000, konv_c2m_ms=Mc.conv_mean_s.mean() * 1000,
            cpu_m2c_pct=Mm.cpu_mean.mean(), cpu_c2m_pct=Mc.cpu_mean.mean(),
            loss_c2m_10dtk_pct=rate("c2m", 10, "loss_pct"), loss_c2m_20dtk_pct=rate("c2m", 20, "loss_pct"),
            loss_m2c_10dtk_pct=rate("m2c", 10, "loss_pct"), loss_m2c_20dtk_pct=rate("m2c", 20, "loss_pct"),
            cpu_m2c_10dtk_pct=rate("m2c", 10, "cpu_mean"), cpu_m2c_20dtk_pct=rate("m2c", 20, "cpu_mean"),
            integritas_pct=S.integrity_pct.mean()))
    T = pd.DataFrame(rows)
    T.round(4).to_csv(os.path.join(a.out, "tabel_antar_laptop.csv"), index=False)

    # grafik 3 panel
    fig, axs = plt.subplots(1, 3, figsize=(10.5, 3.1), dpi=170)
    marks = ["o", "s", "^", "D", "v", "P"]
    ref = None
    for i, (n, env, S) in enumerate(runs):
        mc = S[(S.scenario == "matrix") & (S.direction == "c2m")].sort_values("rep")
        axs[0].plot(mc.rate_per_min, mc.success_pct, marker=marks[i % 6], ms=4, lw=1.1, label=n)
        ref = mc
    if ref is not None and len(ref):
        axs[0].plot(ref.rate_per_min, 100 - ref.loss_model_pct, "k--", lw=1, label="model polling")
    axs[0].set_xlabel("Laju kirim (pesan/menit)", fontsize=8); axs[0].set_ylabel("Keberhasilan CoAP→MQTT (%)", fontsize=8)
    axs[0].legend(fontsize=6); axs[0].grid(alpha=.3); axs[0].tick_params(labelsize=7)
    x = np.arange(len(T)); w = 0.38
    for ax, (c1, c2), ttl in ((axs[1], ("e2e_m2c_ms", "e2e_c2m_ms"), "Delay ujung ke ujung rerata (ms)"),
                              (axs[2], ("cpu_m2c_pct", "cpu_c2m_pct"), "CPU conversion server rerata (%)")):
        ax.bar(x - w / 2, T[c1], w, label="MQTT→CoAP", color="#444", edgecolor="k")
        ax.bar(x + w / 2, T[c2], w, label="CoAP→MQTT", color="#bbb", edgecolor="k")
        ax.set_xticks(x); ax.set_xticklabels(T.laptop, fontsize=7); ax.set_title(ttl, fontsize=8)
        ax.tick_params(labelsize=7); ax.grid(axis="y", alpha=.3)
        if c1 == "e2e_m2c_ms":      # selisih ~100x antar arah: skala log agar kedua arah terlihat
            ax.set_yscale("log"); ax.set_ylim(1, 3000); ax.set_title(ttl + ", skala log", fontsize=8)
        else:
            ax.set_ylim(0, max(T[c1].max(), T[c2].max()) * 1.3)
        ax.legend(fontsize=6, loc="upper left" if c1 == "e2e_m2c_ms" else "upper right", ncol=2)
    fig.tight_layout(); fig.savefig(os.path.join(a.out, "fig_antar_laptop.png")); plt.close(fig)
    print(T[["laptop", "cpu", "ram", "sukses_m2c_pct", "sukses_c2m_pct", "e2e_m2c_ms", "e2e_c2m_ms", "cpu_m2c_pct", "cpu_c2m_pct",
             "loss_c2m_10dtk_pct", "loss_c2m_20dtk_pct"]].round(2).to_string(index=False))
    print("[gabung] ->", a.out)


if __name__ == "__main__":
    main()
