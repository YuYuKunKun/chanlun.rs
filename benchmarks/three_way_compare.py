#!/usr/bin/env python3
"""三方对比：对照层(chan.py) / 原生层(Rust core CLI) / 绑定层(PyO3)。

本脚本产出两个 Python 层的分析文件与耗时：
  - 对照层 ref     : chanlun.chan 参考实现
  - 绑定层 binding : chanlun._chanlun (PyO3)
原生层由 shell 调 `target/release/chanlun read`，并用 TMPDIR 把产物落到 native/。

用法:
  PYTHONPATH=benchmarks/.cache/newpkg python3 benchmarks/three_way_compare.py \
      --nb chanlun-py/tests/btcusd-300-1761327300-1776327900.nb \
      --out benchmarks/.cache/three_way --repeat 3
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import gc


def 静音():
    try:
        import chanlun
        chanlun.set_rs_log_level("off")
    except Exception:
        pass
    try:
        from loguru import logger
        logger.remove()
        logger.disable("")
    except Exception:
        pass


def 生产(mod, nb: str, 输出根: str, repeat: int):
    cfg = mod.缠论配置.不推送()
    # 计时：只测「读文件 + 分析」，不含保存
    样本 = []
    for _ in range(repeat):
        gc.collect()
        t0 = time.perf_counter()
        obs = mod.观察者.读取数据文件(nb, cfg)
        # 访问一遍各序列，确保分析真正完成（对照 Python 的惰性计算）
        _ = (len(obs.笔序列), len(obs.线段序列), len(obs.中枢序列),
             len(obs.扩展线段序列), len(obs.扩展中枢序列))
        样本.append(time.perf_counter() - t0)

    # 保存产物（计时单独测）
    t0 = time.perf_counter()
    目录 = obs.测试_保存数据(输出根)
    保存耗时 = time.perf_counter() - t0

    计数 = {
        "普K": len(obs.普通K线序列),
        "笔": len(obs.笔序列),
        "线段": len(obs.线段序列),
        "中枢": len(obs.中枢序列),
        "扩展线段": len(obs.扩展线段序列),
        "扩展中枢": len(obs.扩展中枢序列),
    }
    return min(样本), 保存耗时, 目录, 计数


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nb", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeat", type=int, default=3)
    args = ap.parse_args()

    静音()
    import chanlun
    from chanlun import chan

    print(f"绑定层实现: {chanlun._chanlun.__file__}")
    print(f"对照层实现: {chan.__file__}")
    print(f"数据: {args.nb} ({os.path.getsize(args.nb)//48} 根)\n")

    结果 = {}
    for 名, mod, 子目录 in (("对照层(chan.py)", chan, "ref"),
                            ("绑定层(PyO3)", chanlun, "binding")):
        输出根 = os.path.join(args.out, 子目录)
        os.makedirs(输出根, exist_ok=True)
        分析耗时, 保存耗时, 目录, 计数 = 生产(mod, args.nb, 输出根, args.repeat)
        结果[名] = (分析耗时, 保存耗时, 计数)
        print(f"[{名}] 分析 {分析耗时:.4f}s  保存 {保存耗时:.4f}s")
        print(f"    产物目录: {目录}")
        print(f"    计数: {计数}")

    print("\n== 对照层 / 绑定层 计数是否一致 ==")
    r, b = 结果["对照层(chan.py)"][2], 结果["绑定层(PyO3)"][2]
    print("一致" if r == b else f"不一致!\n  ref={r}\n  binding={b}")


if __name__ == "__main__":
    主()
