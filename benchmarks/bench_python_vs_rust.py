#!/usr/bin/env python3
"""chanlun(Rust) vs chanlun.chan(Python 参考实现) 运行效率对比。

同一份 .nb 数据、同一份缠论配置，分别走：
  - Rust  : chanlun.观察者 / chanlun.立体分析器（PyO3 扩展 chanlun._chanlun）
  - Python: chanlun.chan.观察者 / chanlun.chan.立体分析器（wheel 内置的参考实现）

测量项：
  1. kline_create   仅构造 N 根 普K 对象
  2. feed           构造 + 增加原始K线（增量管线，含分型/笔/线段/中枢）
  3. read_file      观察者.读取数据文件()：读盘 + 全量分析
  4. reanalysis     已建好的观察者上反复 静态重新分析()
  5. multiframe     立体分析器 多周期合成 + 分发

用法：
  python3 benchmarks/bench_python_vs_rust.py --sizes 500,2500
  python3 benchmarks/bench_python_vs_rust.py --sizes 2500,10000,50003 --repeat 1
"""

from __future__ import annotations

import argparse
import gc
import os
import statistics
import struct
import sys
import time

import chanlun
from chanlun import chan


# ---------------------------------------------------------------- 环境准备

def 静音():
    """关掉双端日志，避免日志 I/O 干扰计时。"""
    try:
        chanlun.set_rs_log_level("off")
    except Exception:
        pass
    try:
        from loguru import logger
        logger.remove()
        logger.disable("")  # 全局关闭，防止后续 set_log_level 重新挂 handler
    except Exception:
        pass


文件 = {
    "big": "chanlun-py/tests/btcusd-300-1761327300-1776327900.nb",    # 50003 根
    "small": "chanlun-py/tests/btcusd-300-1777649100-1778398800.nb",  # 2500 根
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


缓存目录 = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache")


def 写nb(bars):
    """把切片写成独立的 .nb（文件名需符合 符号-周期-起-止.nb 约定）。"""
    os.makedirs(缓存目录, exist_ok=True)
    起, 止 = int(bars[0][0]), int(bars[-1][0])
    # 文件名必须严格是 {符号}-{周期}-{起}-{止}.nb（4 段），否则 chan.py 解析失败
    路径 = os.path.join(缓存目录, f"{符号}-{周期}-{起}-{止}.nb")
    if not os.path.exists(路径):
        with open(路径, "wb") as f:
            for b in bars:
                f.write(struct.pack(">6d", *b))
    return 路径


def rss_kb() -> int:
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * (os.sysconf("SC_PAGE_SIZE") // 1024)


# ---------------------------------------------------------------- 计时工具

class 计时:
    def __init__(self, 名称, repeat=3):
        self.名称 = 名称
        self.repeat = repeat
        self.样本 = []
        self.附带 = {}

    def 跑(self, fn):
        for _ in range(self.repeat):
            gc.collect()
            t0 = time.perf_counter()
            r = fn()
            self.样本.append(time.perf_counter() - t0)
        return r

    @property
    def 最好(self):
        return min(self.样本)

    @property
    def 中位(self):
        return statistics.median(self.样本)


# ---------------------------------------------------------------- 被测任务

def 任务_构造K线(mod, bars):
    return [mod.K线.创建普K(f"k{i}", int(ts), o, h, l, c, v, i, 周期)
            for i, (ts, o, h, l, c, v) in enumerate(bars)]


def 任务_投喂(mod, bars):
    """每一轮都新建 K线对象 —— K线对象会被写入指标，复用会带入上一轮状态。"""
    cfg = mod.缠论配置()
    obs = mod.观察者(符号, 周期, cfg)
    for i, (ts, o, h, l, c, v) in enumerate(bars):
        obs.增加原始K线(mod.K线.创建普K(f"k{i}", int(ts), o, h, l, c, v, i, 周期))
    return obs


def 任务_读文件(mod, 路径):
    return mod.观察者.读取数据文件(路径, mod.缠论配置())


def 任务_重分析(obs, times):
    for _ in range(times):
        obs.静态重新分析()
    return obs


def 任务_多周期(mod, bars, 周期组):
    a = mod.立体分析器(符号, 周期组)
    for i, (ts, o, h, l, c, v) in enumerate(bars):
        a.投喂K线(mod.K线.创建普K(f"k{i}", int(ts), o, h, l, c, v, i, 周期))
    return a


def 计数(obs):
    return (len(obs.笔序列), len(obs.线段序列), len(obs.中枢序列))


# ---------------------------------------------------------------- 主流程

def 跑一组(bars, 路径, repeat):
    n = len(bars)
    结果 = {}

    def 进度(msg):
        print(f"    … {msg}", flush=True)

    # 1) 构造普K
    进度("kline_create")
    for 名, mod in (("Rust", chanlun), ("Python", chan)):
        t = 计时(名, repeat)
        t.跑(lambda m=mod: 任务_构造K线(m, bars))
        结果[("kline_create", 名)] = t

    # 2) 构造 + 增量投喂（每轮新建对象，避免复用带入指标状态）
    obs = {}
    for 名, mod in (("Rust", chanlun), ("Python", chan)):
        进度(f"feed [{名}]")
        t = 计时(名, repeat)
        obs[名] = t.跑(lambda m=mod: 任务_投喂(m, bars))
        结果[("feed", 名)] = t

    # 输出一致性校验
    c_rs, c_py = 计数(obs["Rust"]), 计数(obs["Python"])
    一致 = c_rs == c_py

    # 3) 读取数据文件（读盘 + 全量分析）
    for 名, mod in (("Rust", chanlun), ("Python", chan)):
        进度(f"read_file [{名}]")
        t = 计时(名, repeat)
        t.跑(lambda m=mod: 任务_读文件(m, 路径))
        结果[("read_file", 名)] = t

    # 4) 静态重新分析（已是增量后的状态）
    for 名 in ("Rust", "Python"):
        进度(f"reanalysis [{名}]")
        t = 计时(名, repeat)
        t.跑(lambda o=obs[名]: 任务_重分析(o, 1))
        结果[("reanalysis", 名)] = t

    # 5) 多周期（立体分析器）——用较小的子集控制耗时
    mf_n = min(n, 5000)
    mf_bars = bars[:mf_n]
    周期组 = [周期, 周期 * 5, 周期 * 30]
    for 名, mod in (("Rust", chanlun), ("Python", chan)):
        进度(f"multiframe [{名}] n={mf_n}")
        t = 计时(名, max(1, repeat // 2) if repeat > 1 else 1)
        t.跑(lambda m=mod: 任务_多周期(m, mf_bars, 周期组))
        结果[("multiframe", 名)] = t

    结果["_一致"] = 一致
    结果["_计数"] = (c_rs, c_py)
    结果["_量级"] = {"multiframe_n": mf_n}
    return 结果


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="2500")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--source", choices=["big", "small"], default="big",
                    help="取数来源；默认 big(50003 根) 上切片，保证各档数据同源可比")
    args = ap.parse_args()

    静音()
    sizes = [int(x) for x in args.sizes.split(",") if x.strip()]

    print(f"Python {sys.version.split()[0]} | chanlun {chanlun.__file__}")
    print(f"repeat={args.repeat}, 配置=默认缠论配置, 数据源={args.source} ({文件[args.source]})\n")

    源 = 读nb(文件[args.source])
    for size in sizes:
        路径 = 文件[args.source]
        bars = 源[:size] if size < len(源) else 源
        if not bars:
            print(f"[跳过] 没有 {size} 根的数据")
            continue
        print("=" * 78)
        print(f"数据: 目标 {size} 根 (实际 {len(bars)})  {路径}")
        print("=" * 78)
        t0 = time.perf_counter()
        rep = args.repeat if len(bars) <= 10000 else max(1, args.repeat - 1)
        读路径 = 写nb(bars)  # 保证 read_file 只读当前切片，而非整个 fixture
        结果 = 跑一组(bars, 读路径, rep)
        print(f"（repeat={rep}，本轮总耗时 {time.perf_counter() - t0:.1f}s）\n")

        c_rs, c_py = 结果["_计数"]
        flag = "✓ 一致" if 结果["_一致"] else "✗ 不一致"
        print(f"输出校验: 笔/线段/中枢  Rust={c_rs}  Python={c_py}  {flag}\n")

        print(f"{'任务':<16}{'Rust(s)':>10}{'Python(s)':>12}{'倍数':>10}{'Rust/bar(µs)':>14}")
        print("-" * 62)
        for 任务名 in ("kline_create", "feed", "read_file", "reanalysis", "multiframe"):
            t_rs = 结果[(任务名, "Rust")]
            t_py = 结果[(任务名, "Python")]
            rs, py = t_rs.最好, t_py.最好
            倍数 = py / rs if rs else float("nan")
            nn = len(bars)
            per = rs / nn * 1e6
            print(f"{任务名:<16}{rs:>10.4f}{py:>12.4f}{倍数:>9.1f}x{per:>14.2f}")
        print()


if __name__ == "__main__":
    主()
