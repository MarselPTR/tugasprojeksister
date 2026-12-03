"""Analisis hasil eksperimen: hitung metrik, tulis CSV (mentah + ringkasan) dan grafik.

Pemakaian:  python analyze.py --run results/final

Definisi metrik (lihat juga laporan):
  keberhasilan konversi = N diterima di tujuan / N dikirim dari sumber * 100%
  conversion loss       = (N dikirim - N diterima) / N dikirim * 100%
  delay konversi        = waktu konversi selesai - waktu conversion server menerima data
                          (selesai MINUS terima, bernilai positif; definisi di PDF tugas tertulis terbalik)
  delay ujung ke ujung  = waktu aplikasi tujuan menerima - waktu aplikasi sumber mengirim
  CPU / memori          = psutil pada proses conversion server (100% = satu core penuh)
"""
import argparse
import json
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ARTICLE = pd.DataFrame([  # Tabel 2.2 pada PDF tugas (hasil artikel acuan)
    ("m2c", 10, 52.43407, 52.9, 0.0), ("m2c", 20, 53.11167, 53.5, 0.0),
    ("c2m", 10, 0.179852, 0.1, 92.53731), ("c2m", 20, 0.182637, 0.1, 95.52239),
], columns=["direction", "rate_per_s", "delay_s", "rtt_s", "loss_pct"])

DIR_NAME = {"m2c": "MQTT ke CoAP", "c2m": "CoAP ke MQTT"}


def rd(path):
    if not os.path.exists(path):
        return pd.DataFrame(columns=["ts", "event", "message_id", "sha", "extra"])
    return pd.read_csv(path, dtype={"message_id": str, "sha": str, "extra": str}, keep_default_na=False)


def first_by_id(df):
    return df.sort_values("ts").drop_duplicates("message_id", keep="first").set_index("message_id")


def analyze_job(run, rec, coap):
    d, tag = rec["direction"], rec["tag"]
    jdir = os.path.join(run, rec["dir"].replace("\\", "/"))   # manifest dari Windows memakai backslash
    src = rd(os.path.join(jdir, "source.csv"))
    sent = first_by_id(src[src.event == "sent"])
    conv = rd(os.path.join(jdir, "conv.csv"))
    cpu = pd.read_csv(os.path.join(jdir, "cpu.csv")) if os.path.exists(os.path.join(jdir, "cpu.csv")) else pd.DataFrame()

    if d == "m2c":
        dest_all = coap[(coap.event == "stored") & (coap.extra == "m2c") & coap.message_id.str.startswith(tag)]
        recv = first_by_id(conv[conv.event == "received"])
        cstart = recv.ts
    else:
        dest_all = rd(os.path.join(jdir, "dest.csv"))
        dest_all = dest_all[(dest_all.event == "received") & dest_all.message_id.str.startswith(tag)]
        cstart = first_by_id(conv[conv.event == "received"]).ts
    dest = first_by_id(dest_all)
    cend = first_by_id(conv[conv.event == "convert_end"]).ts
    n_dups = int(len(dest_all) - len(dest))

    m = pd.DataFrame(index=sent.index)
    m["sequence"] = m.index.str[-6:].astype(int)
    m["sent_ts"] = sent.ts
    m["conv_recv_ts"] = cstart.reindex(m.index)
    m["conv_end_ts"] = cend.reindex(m.index)
    m["dest_ts"] = dest.ts.reindex(m.index)
    m["delivered"] = m.dest_ts.notna()
    m["e2e_s"] = m.dest_ts - m.sent_ts
    m["conv_s"] = m.conv_end_ts - m.conv_recv_ts
    m["poll_wait_s"] = (m.conv_recv_ts - m.sent_ts) if d == "c2m" else np.nan
    m["sha_src"] = sent.sha
    m["sha_dst"] = dest.sha.reindex(m.index)
    m["integrity_ok"] = np.where(m.delivered, m.sha_src == m.sha_dst, np.nan)
    t0 = m.sent_ts.min()
    m["rel_sent_s"] = m.sent_ts - t0
    m = m.sort_values("sequence")

    # RTT CoAP (POST -> ACK): m2c = POST conversion ke CoAP server, c2m = POST client sumber
    if d == "m2c":
        rtt = m.conv_s.dropna()
    else:
        ack = src[src.event == "ack"].copy()
        rtt = ack.extra.apply(lambda s: json.loads(s)["rtt"]) if len(ack) else pd.Series(dtype=float)

    n_sent, n_ok = len(m), int(m.delivered.sum())
    dur = m.sent_ts.max() - t0
    window = (cpu.ts >= t0) & (cpu.ts <= m.sent_ts.max() + 1.0) if len(cpu) else []
    cw = cpu[window] if len(cpu) else cpu
    # verifikasi GET (m2c): hash yang dibaca GET client sama dengan hash yang dikirim publisher
    get_total = get_ok = np.nan
    if d == "m2c":
        v = rd(os.path.join(jdir, "verify.csv"))
        v = v[(v.event == "get") & v.message_id.str.startswith(tag)]
        get_total = len(v)
        get_ok = int((v.sha.values == sent.sha.reindex(v.message_id).values).sum()) if len(v) else 0

    row = dict(scenario=rec["scenario"], direction=d, rep=rec["rep"], rate_per_s=rec["rate_per_s"],
               rate_per_min=rec["rate_per_min"], n_sent=n_sent, n_received=n_ok,
               success_pct=100.0 * n_ok / n_sent if n_sent else np.nan,
               loss_pct=100.0 * (n_sent - n_ok) / n_sent if n_sent else np.nan,
               e2e_mean_s=m.e2e_s.mean(), e2e_p95_s=m.e2e_s.quantile(0.95), e2e_max_s=m.e2e_s.max(),
               conv_mean_s=m.conv_s.mean(), conv_p95_s=m.conv_s.quantile(0.95),
               poll_wait_mean_s=m.poll_wait_s.mean(), rtt_mean_s=float(np.mean(rtt)) if len(rtt) else np.nan,
               cpu_mean=cw.cpu_percent.mean() if len(cw) else np.nan,
               cpu_peak=cw.cpu_percent.max() if len(cw) else np.nan,
               cpu_p95=cw.cpu_percent.quantile(0.95) if len(cw) else np.nan,
               rss_mean_mb=cw.rss_mb.mean() if len(cw) else np.nan,
               integrity_pct=100.0 * m.integrity_ok.dropna().mean() if n_ok else np.nan,
               duplicates=n_dups, get_total=get_total, get_integrity_ok=get_ok,
               send_duration_s=dur, payload_bytes=rec.get("payload_bytes"))
    # per menit (bin menurut waktu kirim; CPU menurut waktu dinding)
    n_min = max(1, int(math.ceil(rec["minutes"] - 1e-9)))
    pm = []
    for k in range(n_min):
        lo, hi = k * 60, (k + 1) * 60
        sel = m[(m.rel_sent_s >= lo) & (m.rel_sent_s < hi)]
        csel = cpu[(cpu.ts - t0 >= lo) & (cpu.ts - t0 < hi)] if len(cpu) else cpu
        pm.append(dict(scenario=rec["scenario"], direction=d, rep=rec["rep"], minute=k + 1,
                       n_sent=len(sel), n_received=int(sel.delivered.sum()),
                       e2e_mean_s=sel.e2e_s.mean(), conv_mean_s=sel.conv_s.mean(),
                       cpu_mean=csel.cpu_percent.mean() if len(csel) else np.nan))
    return row, pm, m


def make_figs(run, summ, pm, outdir):
    figs = []
    mat = pm[pm.scenario == "matrix"]
    if len(mat):
        reps = sorted(mat.rep.unique())
        cmap = plt.get_cmap("viridis")
        spec = [("e2e_mean_s", "Delay ujung ke ujung rerata (s)", "e2e"),
                ("conv_mean_s", "Delay konversi rerata (s)", "conv"),
                ("cpu_mean", "CPU conversion server rerata (% satu core)", "cpu")]
        for d in ("m2c", "c2m"):
            for col, ylab, key in spec:
                fig, ax = plt.subplots(figsize=(6.2, 3.4), dpi=150)
                for i, r in enumerate(reps):
                    s = mat[(mat.direction == d) & (mat.rep == r)].sort_values("minute")
                    if s.empty:
                        continue
                    rate = int(summ[(summ.scenario == "matrix") & (summ.direction == d) & (summ.rep == r)].rate_per_min.iloc[0])
                    ax.plot(s.minute, s[col], marker="o", ms=3, lw=1.2, color=cmap(i / max(1, len(reps) - 1)),
                            label=f"P{r} ({rate}/mnt)")
                ax.set_xlabel("Menit ke-"); ax.set_ylabel(ylab)
                ax.set_title(f"{DIR_NAME[d]}: {ylab.split(' (')[0]} per menit", fontsize=9)
                ax.grid(alpha=.3); ax.legend(fontsize=6, ncol=2, title="Pengulangan (laju)", title_fontsize=6)
                ax.set_xticks(sorted(mat.minute.unique()))
                fig.tight_layout()
                p = os.path.join(outdir, f"fig_matrix_{key}_{d}.png"); fig.savefig(p); plt.close(fig); figs.append(p)
    rt = summ[summ.scenario.str.startswith("rate")]
    if len(rt):
        g = rt.groupby(["direction", "rate_per_s"]).agg(loss=("loss_pct", "mean"), e2e=("e2e_mean_s", "mean"),
                                                         cpu=("cpu_mean", "mean")).reset_index()
        fig, axs = plt.subplots(1, 3, figsize=(7.4, 2.6), dpi=150)
        for ax, (col, lab) in zip(axs, [("loss", "Conversion loss (%)"), ("e2e", "Delay ujung ke ujung (s)"), ("cpu", "CPU (% satu core)")]):
            for j, d in enumerate(("m2c", "c2m")):
                s = g[g.direction == d].sort_values("rate_per_s")
                ax.bar(np.arange(len(s)) + j * 0.38, s[col], width=0.36, label=DIR_NAME[d], color=["#444", "#aaa"][j], edgecolor="k")
                ax.set_xticks(np.arange(len(s)) + 0.19); ax.set_xticklabels([f"{int(v)}/dtk" for v in s.rate_per_s], fontsize=7)
            ax.set_title(lab, fontsize=8); ax.grid(axis="y", alpha=.3); ax.tick_params(labelsize=7)
        axs[0].set_ylim(0, axs[0].get_ylim()[1] * 1.3)      # ruang di atas batang untuk legenda
        axs[0].legend(fontsize=6, loc="upper left")
        fig.tight_layout(); p = os.path.join(outdir, "fig_rate_tests.png"); fig.savefig(p); plt.close(fig); figs.append(p)
    # loss c2m: terukur vs model polling
    mc = summ[(summ.scenario == "matrix") & (summ.direction == "c2m")].sort_values("rate_per_s")
    if len(mc):
        fig, ax = plt.subplots(figsize=(5.4, 3.0), dpi=150)
        ax.plot(mc.rate_per_min, mc.loss_pct, "ko-", ms=4, label="terukur")
        ax.plot(mc.rate_per_min, mc.loss_model_pct, "k--", marker="s", ms=3, label="model polling 1/T")
        ax.set_xlabel("Laju kirim (pesan/menit)"); ax.set_ylabel("Conversion loss (%)")
        ax.set_title("CoAP ke MQTT: loss terukur vs model", fontsize=9); ax.grid(alpha=.3); ax.legend(fontsize=7)
        fig.tight_layout(); p = os.path.join(outdir, "fig_matrix_loss_c2m.png"); fig.savefig(p); plt.close(fig); figs.append(p)
    return figs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--poll-interval", type=float, default=None)
    a = ap.parse_args()
    run = os.path.abspath(a.run)
    manifest = json.load(open(os.path.join(run, "manifest.json"), encoding="utf-8"))
    env = json.load(open(os.path.join(run, "environment.json"), encoding="utf-8"))
    T = a.poll_interval or env["parameter"].get("poll_interval", 1.0)
    out = os.path.join(run, "analysis"); data = os.path.join(out, "data")
    os.makedirs(data, exist_ok=True)
    coap = rd(os.path.join(run, "coap_server.csv"))

    rows, pms = [], []
    for rec in sorted(manifest, key=lambda r: (r["scenario"], r["rep"], r["direction"])):
        row, pm, msgs = analyze_job(run, rec, coap)
        rows.append(row); pms += pm
        msgs.round(6).to_csv(os.path.join(data, f"messages_{rec['scenario']}_rep{rec['rep']:02d}_{rec['direction']}.csv"))
    summ = pd.DataFrame(rows)
    pm = pd.DataFrame(pms)
    # model teoretis loss CoAP->MQTT: polling tiap T detik hanya membaca pesan TERAKHIR
    summ["loss_model_pct"] = np.where(summ.direction == "c2m", 100 * np.maximum(0, 1 - 1 / (summ.rate_per_s * T)), 0.0)
    summ.round(6).to_csv(os.path.join(out, "summary_runs.csv"), index=False)
    pm.round(6).to_csv(os.path.join(out, "per_minute.csv"), index=False)

    # tabel matriks 4.1
    mat = summ[summ.scenario == "matrix"]
    if len(mat):
        for col, name in (("success_pct", "tabel_keberhasilan_konversi.csv"), ("loss_pct", "tabel_conversion_loss.csv")):
            t = mat.pivot(index="rep", columns="direction", values=col)
            t.insert(0, "laju_pesan_per_menit", mat[mat.direction == "m2c"].set_index("rep").rate_per_min)
            t = t.rename(columns={"m2c": "MQTT_ke_CoAP", "c2m": "CoAP_ke_MQTT"})
            t.loc["Rerata"] = t.mean()
            t.round(3).to_csv(os.path.join(out, name))
    # tabel 10 dan 20 pesan/detik (+ pembanding artikel)
    rt = summ[summ.scenario.str.startswith("rate")]
    if len(rt):
        g = rt.groupby(["direction", "rate_per_s"]).agg(
            ulangan=("rep", "count"), n_sent=("n_sent", "mean"), n_received=("n_received", "mean"),
            success_pct=("success_pct", "mean"), loss_pct=("loss_pct", "mean"),
            e2e_mean_s=("e2e_mean_s", "mean"), conv_mean_s=("conv_mean_s", "mean"), rtt_mean_s=("rtt_mean_s", "mean"),
            cpu_mean=("cpu_mean", "mean"), cpu_peak=("cpu_peak", "max"), cpu_p95=("cpu_p95", "mean"),
            rss_mean_mb=("rss_mean_mb", "mean"), integrity_pct=("integrity_pct", "mean")).reset_index()
        g = g.merge(ARTICLE.rename(columns={"delay_s": "artikel_delay_s", "rtt_s": "artikel_rtt_s", "loss_pct": "artikel_loss_pct"}),
                    on=["direction", "rate_per_s"], how="left")
        g.round(5).to_csv(os.path.join(out, "tabel_rate_vs_artikel.csv"), index=False)
    figs = make_figs(run, summ, pm, out)
    print(f"[analyze] {len(summ)} job dianalisis -> {out}")
    print(summ[["scenario", "direction", "rep", "rate_per_min", "n_sent", "n_received", "success_pct",
                "e2e_mean_s", "conv_mean_s", "cpu_mean", "integrity_pct"]].round(3).to_string(index=False))
    print("gambar:", [os.path.basename(f) for f in figs])


if __name__ == "__main__":
    main()
