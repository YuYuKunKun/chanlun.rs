#!/usr/bin/env python3
"""chanlun(Rust) vs chanlun.chan(Python 参考实现) 内存占用对比。

每个实现跑在独立子进程里，内部测「投喂 N 根 K 线前后」的 RSS 增量，
以隔离解释器基线差异。

用法：
  python3 benchmarks/mem_python_vs_rust.py                 # 默认多种规模
  python3 benchmarks/mem_python_vs_rust.py --bars 2500,50003
  python3 benchmarks/mem_python_vs_rust.py --child rust --bars 2500   # 内部用
"""

from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys

文件 = {
    2500: "chanlun-py/tests/btcusd-300-1777649100-1778398800.nb",
    50003: "chanlun-py/tests/btcusd-300-1761327300-1776327900.nb",
}
周期 = 300
符号 = "btcusd"


def 读nb(路径: str):
    out = []
    with open(路径, "rb") as f:
        while True:
            b = f.read(48)
            if len(b) < 48:
                break
            out.append(struct.unpack(">6d", b))
    return out


def rss_kb() -> int:
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * (os.sysconf("SC_PAGE_SIZE") // 1024)


def 子进程主(side: str, n: int):
    import chanlun
    from chanlun import chan
    try:
        chanlun.set_rs_log_level("off")
    except Exception:
        pass
    try:
        from loguru import logger
        logger.remove()
        logger.disable("")
    except Exception:
        pass

    路径 = 文件[max(文件)]
    bars = 读nb(路径)[:n]
    mod = chanlun if side == "rust" else chan

    gc_before = rss_kb()
    cfg = mod.缠论配置()
    obs = mod.观察者(符号, 周期, cfg)
    ks = [mod.K线.创建普K(f"k{i}", int(ts), o, h, l, c, v, i, 周期)
          for i, (ts, o, h, l, c, v) in enumerate(bars)]
    for k in ks:
        obs.增加原始K线(k)
    gc_after = rss_kb()

    print(f"{side}|{n}|{gc_before}|{gc_after}|{len(obs.笔序列)}|{len(obs.线段序列)}|{len(obs.中枢序列)}")


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", default="2500,10000,50003")
    ap.add_argument("--child")
    ap.add_argument("--child-bars", type=int, default=0)
    args = ap.parse_args()

    if args.child:
        子进程主(args.child, args.child_bars)
        return

    sizes = [int(x) for x in args.bars.split(",") if x.strip()]
    this = os.path.abspath(__file__)
    print(f"{'规模':>8}{'Rust RSS增量(MB)':>20}{'Py RSS增量(MB)':>20}{'倍数':>8}{'笔/线段/中枢一致':>22}")
    print("-" * 80)
    for n in sizes:
        行 = {}
        for side in ("rust", "python"):
            r = subprocess.run(
                [sys.executable, this, "--child", side, "--child-bars", str(n)],
                capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(this)),
            )
            if r.returncode != 0:
                print(f"[{side} {n}] 失败:\n{r.stderr[-800:]}")
                行[side] = None
                continue
            side_, n_, before, after, b, s, h = r.stdout.strip().split("|")
            行[side] = (int(after) - int(before), (b, s, h))
        if not all(行.values()):
            continue
        dr, cr = 行["rust"]
        dp, cp = 行["python"]
        print(f"{n:>8}{dr/1024:>20.1f}{dp/1024:>20.1f}{dp/dr if dr else float('nan'):>7.1f}x"
              f"{'✓' if cr == cp else '✗ ' + str(cr) + ' vs ' + str(cp):>22}")


if __name__ == "__main__":
    主()
