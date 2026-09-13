#!/usr/bin/env python3
"""三方产物逐文件对比：对照层(ref/chan.py) / 原生层(native/Rust CLI) / 绑定层(binding/PyO3)。

用法:
  python3 benchmarks/three_way_diff.py --root benchmarks/.cache/three_way [--max-diff 5]
"""

from __future__ import annotations

import argparse
import os
import sys


def 找目录(层根: str):
    """返回 {起_止: 目录路径}。"""
    out = {}
    if not os.path.isdir(层根):
        return out
    for 名 in os.listdir(层根):
        路径 = os.path.join(层根, 名)
        if not os.path.isdir(路径):
            continue
        # 目录名形如 Py_btcusd:300_起_止 / Rust_btcusd:300_起_止
        部分 = 名.rsplit("_", 2)
        if len(部分) == 3:
            out[f"{部分[1]}_{部分[2]}"] = 路径
    return out


def 读文本(路径: str):
    with open(路径, "r", encoding="utf-8", errors="replace") as f:
        return f.read().splitlines()


def 比对文件(a: str, b: str, max_diff: int):
    """返回 (状态, 说明)。状态 ∈ {一致, 行数不同, 内容不同}。"""
    ta, tb = 读文本(a), 读文本(b)
    if ta == tb:
        return "一致", f"{len(ta)} 行"
    差异 = []
    for i, (x, y) in enumerate(zip(ta, tb)):
        if x != y:
            差异.append((i + 1, x, y))
            if len(差异) >= max_diff:
                break
    详情 = [f"行数 {len(ta)} vs {len(tb)}"]
    for 行号, x, y in 差异:
        详情.append(f"  L{行号}:\n    A: {x[:160]}\n    B: {y[:160]}")
    return ("行数不同" if len(ta) != len(tb) else "内容不同"), "\n".join(详情)


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--max-diff", type=int, default=3)
    args = ap.parse_args()

    层 = {
        "对照层(chan.py)": 找目录(os.path.join(args.root, "ref")),
        "原生层(Rust)": 找目录(os.path.join(args.root, "native")),
        "绑定层(PyO3)": 找目录(os.path.join(args.root, "binding")),
    }

    for 名, d in 层.items():
        if not d:
            print(f"[警告] {名} 没有产物目录")
            return
    数据键 = sorted(set(层["对照层(chan.py)"]) & set(层["原生层(Rust)"]) & set(层["绑定层(PyO3)"]))
    if not 数据键:
        print("三方没有可配对的数据集")
        return

    for key in 数据键:
        print("=" * 90)
        print(f"数据集 {key}")
        print("=" * 90)
        dirs = {名: d[key] for 名, d in 层.items()}
        文件集 = {名: set(os.listdir(p)) for 名, p in dirs.items()}
        公共 = 文件集["对照层(chan.py)"] & 文件集["原生层(Rust)"] & 文件集["绑定层(PyO3)"]
        仅 = {名: sorted(文件集[名] - 公共) for 名 in 文件集}

        汇总 = {"一致": 0, "行数不同": 0, "内容不同": 0}
        全一致 = True
        for f in sorted(公共):
            a, b, c = (os.path.join(dirs[名], f) for 名 in
                       ("对照层(chan.py)", "原生层(Rust)", "绑定层(PyO3)"))
            状态_pn, 说明_pn = 比对文件(a, b, args.max_diff)   # 对照 vs 原生
            状态_nb, 说明_nb = 比对文件(b, c, args.max_diff)   # 原生 vs 绑定
            if 状态_pn == "一致" and 状态_nb == "一致":
                汇总["一致"] += 1
                print(f"  ✓ {f:<44} 三方一致 ({说明_pn})")
            else:
                全一致 = False
                汇总[状态_pn if 状态_pn != "一致" else 状态_nb] += 1
                print(f"  ✗ {f:<44} 对照↔原生={状态_pn}  原生↔绑定={状态_nb}")
                if 状态_pn != "一致":
                    print(f"      对照↔原生: {说明_pn}")
                if 状态_nb != "一致":
                    print(f"      原生↔绑定: {说明_nb}")

        print(f"\n  公共文件 {len(公共)} 个：{汇总}")
        for 名, 列表 in 仅.items():
            if 列表:
                print(f"  仅 {名} 有: {列表}")
        print(f"  结论: {'三方产出内容完全一致' if 全一致 else '存在不一致'}\n")


if __name__ == "__main__":
    主()
