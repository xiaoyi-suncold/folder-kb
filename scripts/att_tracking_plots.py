"""姿态期望值 vs 实际值对比图 + 跟踪误差统计。

用法：
  python scripts/att_tracking_plots.py ATT_NPZ --out OUT_DIR [--zoom 1700 1850]

ATT_NPZ 需要是 np.load 能读的 npz，含两个数组：
  ATT  = [t, roll, pitch, yaw(rad), des_roll, des_pitch, des_yaw(rad)]
  CTUN = [t, ..., altitude, ...]（第 3 列即 index 2 用于判断是否在空中）
这两个数组可直接由 pymavlink 的 DFReader 或 mavutil 解析后拼出来。
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def downsample(t, y, n=4000):
    idx = np.linspace(0, len(t) - 1, min(n, len(t))).astype(int)
    return t[idx], y[idx]


def wrap(deg):
    return (deg + 180) % 360 - 180


def main() -> int:
    ap = argparse.ArgumentParser(description="姿态跟踪误差与对比图")
    ap.add_argument("npz", help="含 ATT / CTUN 数组的 npz 文件")
    ap.add_argument("--out", default="out/figs", help="输出目录")
    ap.add_argument("--zoom", nargs=2, type=float, default=(0.0, 0.0), metavar=("A", "B"),
                    help="局部放大区间（秒）；省略则取全程中间 15%% 一段")
    ap.add_argument("--flight-alt", type=float, default=3.0, help="判定在空中的高度阈值（米）")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    d = dict(np.load(args.npz, allow_pickle=True))
    att = d["ATT"]
    ctun = d["CTUN"]
    t = att[:, 0]
    roll, pitch = att[:, 1], att[:, 2]
    yaw = np.degrees(np.unwrap(np.radians(att[:, 3])))
    des_roll, des_pitch = att[:, 4], att[:, 5]
    des_yaw = np.degrees(np.unwrap(np.radians(att[:, 6])))

    n = min(len(t), len(ctun))
    flying = (ctun[:n, 2] > args.flight_alt)
    e_roll = roll[:n] - des_roll[:n]
    e_pitch = pitch[:n] - des_pitch[:n]
    e_yaw = wrap(yaw[:n] - des_yaw[:n])

    stats = []
    for name, e in [("横滚", e_roll), ("俯仰", e_pitch), ("航向", e_yaw)]:
        m = flying
        if not m.any():
            stats.append(f"{name}: 无空中样本")
            continue
        stats.append(
            f"{name}: RMSE {np.sqrt(np.mean(e[m] ** 2)):.2f}°, 最大 {np.abs(e[m]).max():.1f}°, "
            f"95% {np.percentile(np.abs(e[m]), 95):.2f}°"
        )

    fig, axes = plt.subplots(3, 1, figsize=(13, 9), sharex=True)
    for ax, (actual, des, label) in zip(axes, [
        (roll, des_roll, "横滚角 (°)"),
        (pitch, des_pitch, "俯仰角 (°)"),
        (yaw, des_yaw, "航向角 (°)"),
    ]):
        tt, aa = downsample(t, actual)
        _, dd = downsample(t, des)
        ax.plot(tt, aa, lw=0.7, color="#1f77b4", label="实际")
        ax.plot(tt, dd, lw=0.7, color="#ff7f0e", alpha=0.85, label="期望")
        ax.set_ylabel(label)
        ax.legend(fontsize=8, loc="upper right")
        ax.grid(alpha=0.25)
    axes[0].set_title(f"姿态期望值 vs 实际值（全程 {t[-1] - t[0]:.0f} s）")
    axes[-1].set_xlabel("时间 (s)")
    fig.tight_layout()
    fig.savefig(out / "att_des_vs_act.png", dpi=130)
    plt.close(fig)

    a, b = (args.zoom if args.zoom[1] > args.zoom[0]
            else (t[0] + (t[-1] - t[0]) * 0.42, t[0] + (t[-1] - t[0]) * 0.58))
    m = (t >= a) & (t <= b)
    fig, axes = plt.subplots(2, 2, figsize=(13, 7))
    for ax, (actual, des, label) in zip(axes.flat[:3], [
        (roll, des_roll, "横滚角 (°)"),
        (pitch, des_pitch, "俯仰角 (°)"),
        (yaw, des_yaw, "航向角 (°)"),
    ]):
        ax.plot(t[m], actual[m], lw=1.0, color="#1f77b4", label="实际")
        ax.plot(t[m], des[m], lw=1.0, color="#ff7f0e", label="期望")
        ax.set_title(f"{label} {a:.0f}–{b:.0f}s", fontsize=10)
        ax.legend(fontsize=8)
        ax.grid(alpha=0.25)
    ax = axes.flat[3]
    ax.plot(t[m], e_roll[m], lw=0.9, label="横滚误差")
    ax.plot(t[m], e_pitch[m], lw=0.9, label="俯仰误差")
    ax.axhline(0, color="k", lw=0.5)
    ax.set_title("跟踪误差 (实际−期望)", fontsize=10)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.25)
    fig.suptitle(f"局部放大：{a:.0f}–{b:.0f} s", fontsize=12)
    fig.tight_layout()
    fig.savefig(out / "att_zoom.png", dpi=130)
    plt.close(fig)

    text = "\n".join(stats)
    (out / "att_stats.txt").write_text(text, encoding="utf-8")
    print(text)
    print(f"\n图已写入：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
