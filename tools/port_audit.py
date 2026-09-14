#!/usr/bin/env python3
"""移植覆盖度审计：对照层(chan.py) → 原生层(chanlun/src) / 绑定层(chanlun-py/src)。

三列矩阵：
  - 对照层：chan.py 的类 / 方法 / 顶层函数
  - 原生层：Rust 核心是否有同名类型 / 方法
  - 绑定层：PyO3 是否把该名字暴露到 Python（`#[pyclass(name=...)]` + 方法）

「缺失」不等于「未移植」：有些是等价替代（函数代替类、私有 helper、合并进别的类型），
有些是 Python 专有机制（异常、datetime 包装、注册表）。分类规则人工确认后固化在本文件，
保证报告可重复生成。

用法:
  python3 tools/port_audit.py                     # 终端摘要
  python3 tools/port_audit.py --report docs/port_coverage.md
"""

from __future__ import annotations

import argparse
import ast
import os
import re
from collections import OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHAN_PY = os.path.join(ROOT, "chan.py")
CORE_SRC = os.path.join(ROOT, "chanlun", "src")
BIND_SRC = os.path.join(ROOT, "chanlun-py", "src")

# ------------------------------------------------------------------ 人工确认的分类

# 类：无法按同名匹配，但功能有等价实现 / 不适用
类分类 = {
    "datetime": ("不适用", "Python `datetime` 兼容包装，核心统一用 i64 时间戳"),
    "ValidationError": ("不适用", "Python 异常类型；核心用 `Result`"),
    "均线工具": ("等价替代", "核心 `指标计算器::_增量SMA/_增量EMA`；绑定层有 `均线工具Py`"),
    "指标": ("等价替代", "核心 `indicators::K线取值`；绑定层有 `指标Py`"),
    "SignalsParser": ("等价替代", "Rust 用 `#[signal]` 宏 + `inventory` 注册表；Python 侧同名实现保留在 `chan_external.py` 并由 `__init__` 懒加载暴露"),
    "信号计算器": ("等价替代", "核心 `SignalEngine`（绑定 `信号引擎`）；Python 侧 `chan_external.信号计算器` 由 `__init__` 懒加载暴露"),
}

# 方法：同名匹配不到，但等价 / 缺口
方法分类 = {
    ("K线", "__bytes__"): ("等价替代", "绑定层 `kline_py.rs` 已实现 `__bytes__`（核心无同名 fn）"),
    ("指标容器", "__getattr__"): ("等价替代", "绑定层 `indicators_py.rs` 已实现"),
    ("指标容器", "__setattr__"): ("等价替代", "绑定层已实现"),
    ("指标容器", "__delattr__"): ("等价替代", "绑定层已实现"),
    ("指标容器", "__getitem__"): ("等价替代", "绑定层已实现"),
    ("指标容器", "__contains__"): ("等价替代", "绑定层已实现"),
    ("虚线", "笔序列"): ("等价替代", "绑定层 `structure_py.rs` 已实现"),
    ("观察者", "观察员"): ("等价替代", "绑定层 `business_py.rs` 已实现（返回自身引用）"),
    ("Factor", "dump"): ("等价替代", "绑定层 `signal_py.rs` 已实现"),
    ("Factor", "load"): ("等价替代", "绑定层已实现"),
    ("Event", "dump"): ("等价替代", "绑定层已实现"),
    ("Event", "load"): ("等价替代", "绑定层已实现"),
    ("Position", "dump"): ("等价替代", "绑定层已实现"),
    ("Position", "load"): ("等价替代", "绑定层已实现"),
    ("基础买卖点", "当前K线"): ("等价替代", "绑定层已暴露"),
    ("基础买卖点", "破位值"): ("等价替代", "绑定层已暴露"),
    ("缠论配置", "兼容旧版本配置"): ("机制不同", "核心用 serde `#[serde(default)]` + 字段白名单，非同名函数"),
}

# 顶层函数
函数分类 = {
    "K线相等": ("等价替代", "核心 `K线::相等`；绑定 `equality_py.rs` 暴露为 `K线相等`"),
    "缠论K线相等": ("等价替代", "同上（绑定已暴露）"),
    "分型相等": ("等价替代", "同上（绑定已暴露）"),
    "缺口相等": ("等价替代", "同上（绑定已暴露）"),
    "线段特征相等": ("等价替代", "同上（绑定已暴露）"),
    "中枢相等": ("等价替代", "同上（绑定已暴露）"),
    "虚线相等": ("等价替代", "同上（绑定已暴露）"),
    "观察者相等": ("等价替代", "同上（绑定已暴露）"),
    "立体分析器相等": ("等价替代", "同上（绑定已暴露）"),
    "set_log_level": ("等价替代", "核心 `log.rs` + 绑定 `set_log_level/set_rs_log_level`"),
    "get_log_level": ("等价替代", "同上"),
    "注入依赖": ("不适用", "Python 注册表机制；Rust 用编译期 inventory"),
    "import_by_name": ("不适用", "Python 动态导入；Rust 用 `#[signal]` 编译期注册"),
    "create_single_signal": ("等价替代", "核心 `Signal::new_empty` / `Signal::new`"),
    "get_signals_config": ("等价替代", "`chan_external.get_signals_config`（SignalsParser 实现），由 `__init__` 懒加载暴露"),
    "测试_读取数据": ("等价替代", "核心 CLI `chanlun read`（`main.rs`）"),
    "测试_周期合成": ("等价替代", "核心 CLI `chanlun synth`（`main.rs`）"),
    "测试_指标挂载": ("不适用", "Python 侧测试辅助"),
    "测试_信号识别": ("不适用", "Python 侧测试辅助"),
}

不适用魔术 = {"__init__", "__repr__", "__str__", "__post_init__", "__hash__"}


# ------------------------------------------------------------------ 解析

_注释块 = re.compile(r"/\*.*?\*/", re.S)
_行注释 = re.compile(r"//[^\n]*")


def _去注释(s: str) -> str:
    return _行注释.sub("", _注释块.sub("", s))


def _配对(s: str, 开: int) -> int:
    depth = 0
    for i in range(开, len(s)):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(s)


def _impl_fns(s: str):
    """返回 {类型名: set(fn 名)}，覆盖所有 impl 块。"""
    out: dict[str, set] = {}
    for m in re.finditer(r"\bimpl\b", s):
        j = s.find("{", m.end())
        if j < 0:
            continue
        head = s[m.end():j].strip()
        target = head.split(" for ", 1)[1] if " for " in head else head
        target = re.split(r"[<{]", target)[0].strip().split("::")[-1].strip()
        if not target:
            continue
        end = _配对(s, j)
        out.setdefault(target, set()).update(
            re.findall(r"\bfn\s+([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)", s[j + 1:end])
        )
    return out


def 抽取对照层():
    tree = ast.parse(open(CHAN_PY, encoding="utf-8").read())
    classes: "OrderedDict[str, list]" = OrderedDict()
    funcs: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            ms = []
            for b in node.body:
                if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    kind = "method"
                    for d in b.decorator_list:
                        dn = ast.unparse(d)
                        if dn == "classmethod":
                            kind = "classmethod"
                        elif dn == "staticmethod":
                            kind = "staticmethod"
                        elif dn == "property":
                            kind = "property"
                    ms.append((b.name, kind))
            classes[node.name] = ms
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs.append(node.name)
    return classes, funcs


def 抽取核心():
    types: dict[str, set] = {}
    for dirpath, _d, files in os.walk(CORE_SRC):
        for f in files:
            if not f.endswith(".rs"):
                continue
            s = _去注释(open(os.path.join(dirpath, f), encoding="utf-8").read())
            for m in re.finditer(
                r"\b(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum)\s+([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)", s
            ):
                types.setdefault(m.group(1), set())
            for t, fns in _impl_fns(s).items():
                types.setdefault(t, set()).update(fns)
    return types


def 抽取绑定():
    """返回 {python 暴露名: set(fn 名)}"""
    struct2py: dict[str, str] = {}
    impls: dict[str, set] = {}
    for dirpath, _d, files in os.walk(BIND_SRC):
        for f in files:
            if not f.endswith(".rs"):
                continue
            s = _去注释(open(os.path.join(dirpath, f), encoding="utf-8").read())
            for m in re.finditer(r"#\[pyclass\(([^)]*)\)\]\s*(?:#\[[^\]]*\]\s*)*pub\s+struct\s+(\w+)", s, re.S):
                attrs, struct = m.group(1), m.group(2)
                nm = re.search(r'name\s*=\s*"([^"]+)"', attrs)
                struct2py[struct] = nm.group(1) if nm else struct
            for t, fns in _impl_fns(s).items():
                impls.setdefault(t, set()).update(fns)
    out: dict[str, set] = {}
    for struct, py in struct2py.items():
        out.setdefault(py, set()).update(impls.get(struct, set()))
    # 绑定层的自由函数（#[pyfunction]）
    for dirpath, _d, files in os.walk(BIND_SRC):
        for f in files:
            if not f.endswith(".rs"):
                continue
            s = _去注释(open(os.path.join(dirpath, f), encoding="utf-8").read())
            for m in re.finditer(r"#\[pyfunction[^\]]*\]\s*(?:#\[[^\]]*\]\s*)*fn\s+([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)", s):
                out.setdefault("__module__", set()).add(m.group(1))

    # 绑定层的 Python 包（`chanlun-py/chanlun/*.py`）：懒加载/包装实现也算已暴露
    py_dir = os.path.join(ROOT, "chanlun-py", "chanlun")
    if os.path.isdir(py_dir):
        for f in sorted(os.listdir(py_dir)):
            if not f.endswith(".py"):
                continue
            s = open(os.path.join(py_dir, f), encoding="utf-8").read()
            for m in re.finditer(
                r"^(?:def|class)\s+([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)", s, re.M
            ):
                out.setdefault(m.group(1), set())
    return out


def 规范化(n: str) -> str:
    return n.lstrip("_")


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report")
    args = ap.parse_args()

    classes, funcs = 抽取对照层()
    core = 抽取核心()
    bind = 抽取绑定()

    bind_all = set()
    for v in bind.values():
        bind_all |= {规范化(x) for x in v}

    行 = []
    真实缺口 = []
    for cls, ms in classes.items():
        core_t = cls if cls in core else None
        bind_t = cls if cls in bind else None
        core_have = {规范化(x) for x in core.get(core_t, set())} if core_t else set()
        bind_have = {规范化(x) for x in bind.get(bind_t, set())} if bind_t else set()
        for m, kind in ms:
            if m in 不适用魔术:
                continue
            key = (cls, m)
            nm = 规范化(m)
            in_core = nm in core_have
            in_bind = nm in bind_have or nm in bind_all
            分类, 说明 = 方法分类.get(key, (None, ""))
            if 分类 is None:
                if in_core or in_bind:
                    分类, 说明 = "已移植", ""
                else:
                    # 类整体已由别的机制承接（不适用/等价替代）时，其方法继承该判定
                    类判定, 类说明 = 类分类.get(cls, (None, ""))
                    if 类判定 in ("不适用", "等价替代", "机制不同"):
                        分类, 说明 = 类判定, f"随 `{cls}` 整体处理：{类说明}"
                    else:
                        分类, 说明 = "缺口", "核心与绑定层均无同名实现"
            if 分类 == "缺口":
                真实缺口.append(("方法", f"{cls}.{m}", 说明))
            行.append((cls, m, kind, core_t, bind_t, in_core, in_bind, 分类, 说明))

    类行 = []
    for cls, ms in classes.items():
        core_t = cls if cls in core else None
        bind_t = cls if cls in bind else None
        分类, 说明 = 类分类.get(cls, ("已移植" if (core_t or bind_t) else "缺口", ""))
        if 分类 == "缺口" and not 说明:
            说明 = "核心与绑定层均无同名类型"
        if 分类 == "缺口":
            真实缺口.append(("类", cls, 说明))
        类行.append((cls, len(ms), core_t, bind_t, 分类, 说明))

    函数行 = []
    for fn in funcs:
        nm = 规范化(fn)
        in_core = any(nm in {规范化(x) for x in v} for v in core.values())
        in_bind = nm in bind_all
        分类, 说明 = 函数分类.get(fn, (None, ""))
        if 分类 is None:
            分类, 说明 = ("已移植", "") if (in_core or in_bind) else ("缺口", "核心与绑定层均无同名实现")
        if 分类 == "缺口":
            真实缺口.append(("函数", fn, 说明))
        函数行.append((fn, in_core, in_bind, 分类, 说明))

    # ---------------- 终端摘要 ----------------
    print("=" * 80)
    print(f"对照层 {len(classes)} 类 / {sum(len(v) for v in classes.values())} 方法 / {len(funcs)} 顶层函数")
    print(f"原生层 {len(core)} 类型；绑定层 {len(bind)} 个 pyclass/模块集合")
    print("=" * 80)
    计数: dict[str, int] = {}
    for *_x, 分类, _s in 行:
        计数[分类] = 计数.get(分类, 0) + 1
    print("方法分类:", 计数)
    print(f"\n真实缺口 {len(真实缺口)} 项:")
    for 类型, 名, 说明 in 真实缺口:
        print(f"  [{类型}] {名:<36} {说明}")

    if not args.report:
        return

    # ---------------- Markdown 报告 ----------------
    def 表(头, 数据):
        出 = ["| " + " | ".join(头) + " |", "|" + "|".join(["---"] * len(头)) + "|"]
        for r in 数据:
            出.append("| " + " | ".join(str(x) for x in r) + " |")
        return "\n".join(出)

    未移植类 = [r for r in 类行 if r[4] != "已移植"]
    缺口方法 = [r for r in 行 if r[7] == "缺口"]
    等价方法 = [r for r in 行 if r[7] in ("等价替代", "不适用", "机制不同")]
    未移植函数 = [r for r in 函数行 if r[3] != "已移植"]

    内容 = [
        "# 移植覆盖度审计：对照层 → 原生层 / 绑定层",
        "",
        "> 由 `tools/port_audit.py --report` 生成。**勿手改**；改动请更新脚本里的分类表。",
        "",
        "## 总览",
        "",
        f"- 对照层 `chan.py`：**{len(classes)} 个类 / {sum(len(v) for v in classes.values())} 个方法 / {len(funcs)} 个顶层函数**",
        f"- 原生层 `chanlun/src`：{len(core)} 个类型",
        f"- 绑定层 `chanlun-py/src`：{len(bind)} 个 pyclass/模块集合",
        f"- 方法判定：{计数}",
        f"- **真实缺口：{len(真实缺口)} 项**",
        "",
        "## 一、真实缺口（对照层有、原生层与绑定层都没有）",
        "",
    ]
    if 真实缺口:
        内容.append(表(["类型", "名称", "说明"], [[a, f"`{b}`", c] for a, b, c in 真实缺口]))
    else:
        内容.append("（无）")

    内容 += ["", "## 二、类覆盖", "", 表(
        ["对照层类", "方法数", "原生层同名类型", "绑定层暴露", "判定", "说明"],
        [[f"`{c}`", n, f"`{t}`" if t else "—", "✓" if b else "—", k, s] for c, n, t, b, k, s in 类行],
    )]

    内容 += ["", "## 三、方法：等价替代 / 不适用 / 机制不同", "", 表(
        ["类.方法", "核心", "绑定", "判定", "说明"],
        [[f"`{c}.{m}`", "✓" if ic else "—", "✓" if ib else "—", k, s] for c, m, _k, _t, _b, ic, ib, k, s in 等价方法],
    )]

    内容 += ["", "## 四、顶层函数", "", 表(
        ["对照层函数", "核心", "绑定", "判定", "说明"],
        [[f"`{f}`", "✓" if ic else "—", "✓" if ib else "—", k, s] for f, ic, ib, k, s in 函数行],
    )]

    open(args.report, "w", encoding="utf-8").write("\n".join(内容) + "\n")
    print(f"\n报告已写出: {args.report}")


if __name__ == "__main__":
    主()
