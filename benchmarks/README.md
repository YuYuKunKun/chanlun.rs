# 指标 O(n²) 修复 + Rust/Python 运行效率对比

## 一、修复摘要

**问题**：Rust 增量投喂每根 K 线都对整条普K序列做一次 O(n) 扫描（指标挂载退化为全表扫描），
累计 O(n²)，导致约 2 万根后被 Python 参考实现反超。

**修复**：照 `chan.py` 的 `指标计算器.计算并挂载(当前K线, 全序列, 配置)` 改成**只算当前这一根**，
前值取 `全序列[-2]`，O(1)/根。批量补齐另设入口，只在 `确保指标已计算` 一次性场景扫描一次。

### 修复前 → 修复后（Rust 增量投喂，同一大文件切片，默认配置）

| 规模 | 修复前 Rust | 修复后 Rust | Rust 提速 | 修复前 Rust/Python | 修复后 Rust/Python |
|---:|---:|---:|---:|---:|---:|
| 2500 | 0.189s | 0.081s | 2.3x | 6.1x 快 | 14.4x 快 |
| 10000 | 2.593s | 0.499s | 5.2x | 3.1x 快 | 16.5x 快 |
| 25000 | 33.06s | 1.422s | **23x** | **0.7x（更慢）** | 17.2x 快 |
| 50003 | 178.99s | 3.424s | **52x** | **0.4x（慢 2.7 倍）** | 19.4x 快 |

Rust 单根成本修复前 76 → 3580 µs（规模 20 倍，成本 47 倍，O(n²)）；
修复后 **32 → 68 µs**（基本线性），全程保持对 Python 15–19 倍优势。

### 其他任务（Rust）

| 任务 | 修复前 50003 | 修复后 50003 |
|---|---:|---:|
| 读取数据文件 | 258.2s | 3.63s（**71x**） |
| 多周期合成（5000 基准） | 0.84s | 0.23s |
| 静态重新分析（50003） | 7.59s | 13.2s（单次采样，见 §5 说明） |

### 根因隔离验证（修复后）

| 规模 | Rust 开指标 | Rust 关指标 | 比值 | Python 开指标 | Rust/Python |
|---:|---:|---:|---:|---:|---:|
| 10000 | 0.50s | 0.49s | **1.0x** | 8.20s | 16.4x |
| 25000 | 1.43s | 1.41s | **1.0x** | 24.46s | 17.1x |

修复前该比值是 5.5x / 16.2x；现在开关指标无差别，O(n²) 项已消除。

## 二、改了什么

对照 `chan.py:2447` 的增量语义：

| 文件 | 改动 |
|---|---|
| `chanlun/src/indicators/calculator.rs` | `计算并挂载(当前K线, 全序列, 配置)` 改为只算当前 K 线；新增 `批量计算并挂载(全序列, 配置)` 与 `指标已就绪(全序列, 配置)`；更新 7 处单测调用点并新增 2 个回归测试 |
| `chanlun/src/kline/chan_kline.rs` | 逐根热路径传入 `普K序列.last()`，调用增量版 |
| `chanlun/src/business/observer.rs` | `确保指标已计算` 先用 `指标已就绪` 快速判定，未就绪才走批量 |
| `chanlun-py/src/indicators_py.rs` | PyO3 `指标计算器.计算并挂载` 此前**忽略**了 `当前K线` 参数，现在真正透传，与 `chan.py` 一致 |

关键点：`_回填新指标`（运行中新增指标参数时回填历史）语义完整保留——只要最后一根 K 线出现新键，
`计算并挂载` 就会触发回填；因此「最后一根就绪 ⇒ 全序列就绪」的不变式成立，`指标已就绪` 可以安全快判。

## 三、验证

1. **Rust 单测**：`cargo test --lib indicators::calculator::tests` → **10/10 通过**
   （含新增的「逐根增量 == 批量」等价性测试、「指标已就绪」判定测试）。
2. **Rust 全量单测**：`cargo test --lib` → **206 passed / 1 failed**。
   唯一失败 `signal::engine::tests::test_call_signal_youwukuncheng` 是**既有问题**：
   `youwukuncheng` 信号已在上一个提交被 `demo.rs` 取代，测试未同步（与本次改动无关）。
3. **Python 端到端双端一致性**：
   - 基线（旧 wheel）：`pytest tests/` → 191 passed / 3 failed / 1 skipped
   - 修复后（新 wheel）：`pytest tests/` → **191 passed / 3 failed / 1 skipped**（失败项完全相同）
   - 3 个既有失败：`Test跨线程身份` ×2、`test_signal_score_out_of_range`，均与指标无关。
   - 指标专项 19 项（`指标挂载`、`MACD行为`、`买卖意义`）修复前后**全过**。
   - 覆盖了动态新增 MACD 参数回填、多指标同时回填、回填值与从头计算一致、同时间戳重算。
4. **性能**：见上表，`benchmarks/result_after.txt`。

## 四、修复前基线（完整对比，旧 wheel）

`Python 3.14.7`，被测为旧 wheel `chanlun 2606.125`（Rust `.so` + 内置 `chanlun.chan`），
默认配置、单线程、关日志、取多次最小值，逐档校验笔/线段/中枢计数一致。

| 任务 | 规模 | Rust | Python | Rust/Python |
|---|---:|---:|---:|---:|
| 构造普K | 50003 | 0.054 | 0.152 | 2.8x 快 |
| 增量投喂 | 2500 | 0.19 | 1.15 | 6.1x 快 |
| 增量投喂 | 10000 | 2.59 | 8.12 | 3.1x 快 |
| 增量投喂 | 25000 | 33.06 | 24.22 | 0.7x |
| 增量投喂 | 50003 | 178.99 | 65.32 | 0.4x |
| 读取数据文件 | 50003 | 258.2 | 68.2 | 0.3x |
| 静态重新分析 | 50003 | 7.59 | 159.35 | 21.0x 快 |
| 多周期（5000 基准） | 5000 | 0.84 | 3.37 | 4.0x 快 |

内存（RSS 增量，独立进程）：Rust 14.1 / 57.3 / 288.7 MB，Python 11.3 / 52.2 / 271.8 MB（2500/10000/50003）
—— Rust 反而略高，绑定层每根 K 线多一层 `Arc`+`RwLock`+PyO3 对象。

## 五、已知局限

- 修复后的 Python 对照是新 wheel 内置的 `chanlun-py/chanlun/chan.py`（8300 行），
  与旧 wheel 内置版（8501 行，差异 406 行）不是同一版本。
  因此**跨版本的 Python 耗时不可直接比**，只有 Rust 的修复前后对比、以及修复后同 wheel 的比值有效。
  `静态重新分析` 的 Python 侧从 159s 降到 7.3s 就来自这个版本差异，与本次改动无关；
  Rust 侧该任务未改动（2500/10000/25000 分别为 0.0041/0.0803/0.9708s，与修复前一致），
  50003 的单次采样 13.2s 偏高，疑为分配器/内存压力噪声，建议补 repeat 复测。
- `reanalysis` 在 50003 仍有超线性（0.97s → 13.2s），说明 `静态重新分析` 内部
  （`线段::分析`/`中枢::分析` 对全序列的重复扫描）仍有优化空间，但不在本次范围。
- 未覆盖：多线程、`CHANLUN_CACHE_MODE=global`、信号引擎逐根更新路径。

## 六、复现

```bash
# ---- 修复验证 ----
cd chanlun && cargo test --lib indicators::calculator::tests

# 构建新 wheel，并解包到 benchmarks/newpkg（不污染当前 Python 环境）
cd chanlun-py && maturin build --release
python3 -m zipfile -e chanlun-py/target/wheels/chanlun-*.whl benchmarks/newpkg/

# 用 PYTHONPATH 让 import chanlun 指向新 wheel
cd chanlun-py && PYTHONPATH=$PWD/../benchmarks/newpkg python3 -m pytest tests/ -q

# ---- 性能 ----
PYTHONPATH=benchmarks/newpkg python3 -u benchmarks/bench_python_vs_rust.py --source big --sizes 2500,10000,25000,50003 --repeat 2
PYTHONPATH=benchmarks/newpkg python3 -u benchmarks/bench_indicators_isolate.py --sizes 10000,25000
python3 -u benchmarks/mem_python_vs_rust.py --bars 2500,10000,50003
```

原始输出：`result_after.txt`（修复后完整基准）、`isolate_after.txt`（修复后隔离）、
`newpkg_tests.txt` / `oldpkg_tests.txt`（集成测试对照）、`result.txt` / `result_small.txt`（修复前）、
`mem.txt`、`isolate.txt`。
