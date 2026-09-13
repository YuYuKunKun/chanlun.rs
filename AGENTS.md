# AGENTS.md — 给后续智能体/开发者的入口

本项目是**缠论技术分析库**：Rust 核心（`chanlun/`）+ PyO3 绑定（`chanlun-py/`），
以 `chan.py`（Python 参考实现）为对照标准。

## 先读什么

| 顺序 | 文件 | 内容 |
|---|---|---|
| 1 | `CLAUDE.md` | 仓库结构、模块图、构建命令、跨切面约束（线程安全/缓存/锁） |
| 2 | **`docs/worklog/README.md`** | **工作档案索引：当前状态、未决问题清单、命令速查** |
| 3 | `docs/worklog/*.md` | 历次改动的根因、方案、验证、遗留问题 |
| 4 | `chanlun/README.md` | Rust 核心的详细 API 文档 |
| 5 | `README.md` | 包使用说明（注意：信号数量等描述已过时，见 worklog P8） |

## 硬性规则

1. **`chan.py` 与 `chanlun-py/chanlun/chan.py` 是对照标准，不得修改。**
   原生层/绑定层必须向它对齐；发现不一致时改 Rust/绑定，不改对照文件。
2. **每次改动都要提交到本地 `develop`，并同步更新 `docs/worklog/`**（新增记录 + 更新
   「当前状态」「未决问题」两节）。**不要 `git push`**，除非明确要求。
3. 验证 Python 侧时，**不要覆盖用户已安装的 wheel**（`~/.local/.../site-packages/chanlun`）。
   用 `maturin build --release` + 解包到 `benchmarks/.cache/newpkg/` + `PYTHONPATH` 指向它。
4. 性能/一致性结论必须给出可复现命令与数字，并标注是单次采样还是多次取最小。

## 常用命令

```bash
# Rust 核心
cd chanlun && cargo build --release && cargo test --lib

# 原生层：Rust CLI（不经过 Python），产物落 TMPDIR
TMPDIR=/tmp/xx chanlun/target/release/chanlun read <file.nb>

# 绑定层 wheel + 集成测试（不污染环境）
cd chanlun-py && maturin build --release
python3 -m zipfile -e chanlun-py/target/wheels/chanlun-*.whl ../benchmarks/.cache/newpkg/
PYTHONPATH=$PWD/../benchmarks/.cache/newpkg python3 -m pytest tests/ -q
```

## 三层对比与性能工具（`benchmarks/`）

| 脚本 | 用途 |
|---|---|
| `bench_python_vs_rust.py` | 对照层 vs 绑定层：K线构造/增量投喂/读文件/静态重分析/多周期 |
| `bench_indicators_isolate.py` | 隔离实验：开/关指标对耗时的影响 |
| `mem_python_vs_rust.py` | 内存（RSS 增量，独立子进程） |
| `three_way_compare.py` | 产出三方分析文件（对照层 + 绑定层） |
| `three_way_diff.py` | 三方产物逐文件比对 |
| `README.md` / `three_way_report.md` | 结论与数据 |

## 移植覆盖度

- 报告：`docs/port_coverage.md`（对照层 → 原生层 / 绑定层 三列矩阵）
- 生成：`python3 tools/port_audit.py --report docs/port_coverage.md`（**报告勿手改**，
  分类规则固化在脚本里；不要手改报告）
- 现状：37 类 / 350 方法 / 22 顶层函数中，真实缺口 **7 项**（见报告第一节）。

## 当前状态（2026-09-13）

- 分支 `develop`，工作区干净；本地领先 `origin/develop` **1 个提交**（`f239ca1`，未推送）。
- 已修复：指标计算 O(n²)；扩展中枢被误弹（`Arc::make_mut` 破坏对象身份）。
- 未决问题见 `docs/worklog/README.md` 的「未决问题」表（P1–P8）。

## 已知既有失败（与上述改动无关，勿误判为新回归）

- Rust：`signal::engine::tests::test_call_signal_youwukuncheng`（信号已被移除，测试未同步）。
- Python：`Test跨线程身份` ×2、`test_signal_primitives.py::test_signal_score_out_of_range`。
