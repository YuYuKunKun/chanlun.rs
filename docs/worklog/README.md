# 工作档案（Work Log）

本目录记录每一次代码改动的**原因、方案、验证结果**，以及过程中发现但尚未处理的问题，
目的是让后续接手的智能体/开发者能在不重读全部历史的情况下继续工作。

## 使用约定

1. 命名：`YYYY-MM-DD-<短横线主题>.md`，一天多次改动可加序号后缀。
2. **每次改动完成后**：在本目录新增一条记录，并更新本文件「当前状态」与「未决问题」两节，
   然后提交到本地 `develop`（**不 push**，除非明确要求）。
3. 记录必须写清：改了什么文件、根因是什么、怎么验证的、留下了什么没做。
4. 事实优先：命令、数字、提交号要能复现，不要写主观推测而不标注。

## 当前状态（最后更新：2026-09-13）

- 分支：`develop`
- 本地领先 `origin/develop`：见下方提交表（`a4399ba` 之前已 push，其余均**未推送**）
- 工作区：无已跟踪改动
- 最近提交：

| 提交 | 说明 |
|---|---|
| `9ae7d65` | 补齐 移植覆盖度缺口：7 项真实缺口全部对齐 chan.py |
| `68f3a1e` | 修正 工作档案状态：不写死领先提交数 |
| `2232db2` | 更新 工作档案：登记移植覆盖度缺口 P9 与审计归档 |
| `1935b26` | 新增 移植覆盖度审计：工具 + 三列矩阵报告 + 档案记录 |
| `1fe8646` | 新增 工作档案与智能体入口 |
| `f239ca1` | 修复 扩展中枢被误弹：扩展线段裁剪不得替换 Arc |
| `a4399ba` | 修复 指标计算 O(n²)：按 chan.py 改回增量挂载（已 push） |

## 未决问题

| # | 问题 | 优先级 | 状态 | 详见 |
|---|---|---|---|---|
| P1 | `Arc::make_mut` 在 `bi.rs:651`、`segment.rs:713/1346`、`algorithm_py.rs:982` 仍有 4 处，未确认是否有身份破坏风险 | 中 | 待排查 | [2026-09-13](2026-09-13-指标与中枢修复.md#遗留-arcmake_mut) |
| P2 | `静态重新分析` 在 50003 根仍超线性（25000→0.97s，50003→13.2s），未定位 | 中 | 待排查 | 同上 |
| P3 | Rust `读取数据文件` 比同路径 `增加原始K线` 慢约 44%（对照层只差 4%），未定位 | 低 | 待排查 | 同上 |
| P4 | 内存无优势：Rust RSS 增量略高于 Python 参考实现（50003 根 288.7 vs 271.8 MB） | 低 | 待决策 | 同上 |
| P5 | 大数据（≥36916 根）的 `扩展中枢序列` 双端一致性**没有自动化测试**（fixture 太大、跑得慢） | 中 | 待决策 | 同上 |
| P6 | `main` 与 `develop` 分叉：合并两个方向都冲突 12 个文件 | 中 | 待决策 | [2026-09-13](2026-09-13-指标与中枢修复.md#main-与-develop-分叉) |
| P7 | 既有失败测试未修：Rust `test_call_signal_youwukuncheng`；Python 3 个（跨线程身份 ×2 + Signal score） | 中 | 待修 | 同上 |
| P8 | 文档与代码脱节：README 写「已注册 8 个信号」实为 6，仍引用已删除的 `youwukuncheng` 信号 | 低 | 待修 | 同上 |
| P9 | 移植覆盖度真实缺口 7 项 | 中 | **已解决**（2026-09-13） | [补齐记录](2026-09-13-补齐移植缺口.md)、`docs/port_coverage.md` |
| P10 | `__init__.pyi` 注释称「自动生成」但仓库无生成器；`随机指标` 存根有多余 property | 低 | 待确认 | [补齐记录](2026-09-13-补齐移植缺口.md) |

## 关键命令速查

```bash
# Rust 核心构建 / 测试
cd chanlun && cargo build --release && cargo test --lib

# 原生层（Rust CLI，产物落 TMPDIR）
TMPDIR=/tmp/xx chanlun/target/release/chanlun read <file.nb>

# 构建绑定层 wheel，并解包到不污染环境的目录
cd chanlun-py && maturin build --release
python3 -m zipfile -e chanlun-py/target/wheels/chanlun-*.whl benchmarks/.cache/newpkg/
PYTHONPATH=$PWD/benchmarks/.cache/newpkg python3 -m pytest tests/ -q

# 运行 Python 侧必须用 PYTHONPATH 指向解包目录，避免动到用户已安装的 wheel

# 性能对比（对照层 chan.py vs 绑定层 PyO3）
python3 -u benchmarks/bench_python_vs_rust.py --source big --sizes 2500,10000,25000,50003 --repeat 2

# 三方产出对比（对照层 / 原生层 / 绑定层）
python3 benchmarks/three_way_compare.py --nb <file.nb> --out benchmarks/.cache/three_way
python3 benchmarks/three_way_diff.py --root benchmarks/.cache/three_way
```

## 归档索引

| 日期 | 主题 | 涉及层 |
|---|---|---|
| 2026-09-13 | [指标 O(n²) 修复 + 扩展中枢 parity 修复](2026-09-13-指标与中枢修复.md) | 原生层 / 绑定层 |
| 2026-09-13 | [移植覆盖度审计](2026-09-13-移植覆盖度审计.md) | 对照层 / 原生层 / 绑定层（只读） |
| 2026-09-13 | [补齐移植覆盖度缺口（P9）](2026-09-13-补齐移植缺口.md) | 绑定层 |

另有常驻文档：**`docs/port_coverage.md`**（移植覆盖度三列矩阵，由 `tools/port_audit.py` 生成）。
