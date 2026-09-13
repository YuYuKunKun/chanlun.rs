#!/usr/bin/env python3
"""隔离实验：确认 Rust 增量投喂在大数据量下变慢的根因是指标「全表扫描」。

背景：Rust `指标计算器::计算并挂载(全序列, 配置)` 每喂一根 K 线都会执行
      `全序列.iter().position(|k| k.macd().is_none())`，即 O(n)/根 → O(n²)；
      而 Python 参考实现 `计算并挂载(当前K线, 全序列, 配置)` 只读 `全序列[-2]`，是 O(1)。

做法：同一规模下分别测 计算指标=True / False 的 feed 耗时。
      关闭指标后 `计算并挂载` 立即返回，O(n²) 项消失；剩下的
      分型/笔/中枢/线段 两端结构相同。

用法：
  python3 benchmarks/bench_indicators_isolate.py --sizes 10000,25000
"""

from __future__ import annotations

import argparse
import gc
import time

import bench_python_vs_rust as B
import chanlun
from chanlun import chan


def 喂(mod, bars, 计算指标: bool):
    cfg = mod.缠论配置()
    cfg.计算指标 = 计算指标
    obs = mod.观察者(B.符号, B.周期, cfg)
    t0 = time.perf_counter()
    for i, (ts, o, h, l, c, v) in enumerate(bars):
        obs.增加原始K线(mod.K线.创建普K(f"k{i}", int(ts), o, h, l, c, v, i, B.周期))
    return time.perf_counter() - t0, obs


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="10000,25000")
    args = ap.parse_args()

    B.静音()
    源 = B.读nb(B.文件["big"])
    print(f"{'规模':>7}{'Rust开指标':>12}{'Rust关指标':>12}{'Py开指标':>12}{'Py关指标':>12}"
          f"{'Rust比值':>10}{'Py比值':>9}")
    print("-" * 76)
    for size in [int(x) for x in args.sizes.split(",") if x.strip()]:
        bars = 源[:size]
        行 = {}
        for 名, mod in (("R", chanlun), ("P", chan)):
            for 开关 in (True, False):
                gc.collect()
                耗时, obs = 喂(mod, bars, 开关)
                行[(名, 开关)] = 耗时
        print(f"{size:>7}{行[('R', True)]:>12.2f}{行[('R', False)]:>12.2f}"
              f"{行[('P', True)]:>12.2f}{行[('P', False)]:>12.2f}"
              f"{行[('R', True)] / 行[('R', False)]:>9.1f}x"
              f"{行[('P', True)] / 行[('P', False)]:>8.1f}x")


if __name__ == "__main__":
    主()
