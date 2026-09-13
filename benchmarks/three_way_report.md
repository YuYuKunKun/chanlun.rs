# 三方对比：对照层(chan.py) / 原生层(Rust core) / 绑定层(PyO3)

> 最终结论：**三方产出内容完全一致**（大数据 19/19、小数据 14/14 公共文件逐字节相同）。
> 期间发现并修复了原生层一处既有 parity 缺陷，详见 §3。

## 0. 三方定义与运行方式

| 层 | 入口 | 说明 |
|---|---|---|
| **对照层** | `chanlun.chan`（wheel 内置的 Python 参考实现 `chan.py`），**唯一标准** | `观察者.读取数据文件` + `测试_保存数据` |
| **原生层** | `chanlun/target/release/chanlun read <.nb>`（release 二进制） | 直接调 Rust 核心，不经过 Python；产物经 `TMPDIR` 落盘 |
| **绑定层** | `chanlun._chanlun`（PyO3 扩展） | 同一个 Rust 核心，外面包一层 Python 绑定 |

三者统一 `缠论配置.不推送()`、同一份 `.nb`、写同一块磁盘（产物目录前缀 `Py_` / `Rust_`）。
数据：2500 根与 50003 根两个 `.nb`。脚本：`three_way_compare.py` + `three_way_diff.py`。

## 1. 产出内容一致性（最终）

| 数据集 | 公共文件 | 一致 | 结论 |
|---|---:|---:|---|
| 50003 根 | 19 | 19 | 三方逐字节相同 |
| 2500 根 | 14 | 14 | 三方逐字节相同 |

- **原生层 ↔ 绑定层**：任何数据集都逐字节一致 —— PyO3 只是外壳，零产出漂移。
- `缠K序列_数据文本.txt`、`分型序列_数据文本.txt` 仅 Rust 两侧产出（调试数据），对照层不写，属实现差异。

## 2. 效率

| 数据集 | 环节 | 对照层 chan.py | 原生层 Rust | 绑定层 PyO3 |
|---|---|---|---|---|
| 2500 根 | 读文件+分析 | 1.1729s | 0.0863s | 0.0862s |
| 2500 根 | 保存 | 0.0076s | — | 0.0028s |
| 50003 根 | 读文件+分析 | 64.9s | 3.22s | 3.21s |
| 50003 根 | 保存 | 0.13s | — | 0.059s |

| 数据集 | 对照/原生 | 对照/绑定 | 原生 vs 绑定 |
|---|---:|---:|---:|
| 2500 根 | 13.6x | 13.6x | 1.00x |
| 50003 根 | ~20x | ~20x | **1.00x** |

- **绑定层相对原生层无可测开销（<1%）**：`读取数据文件` 把「读盘 + 逐根分析」整段放在 Rust 内完成，
  跨语言只回传一个观察者对象，PyO3 的 per-object 成本不在该路径上。
- 真正暴露绑定开销的是**从 Python 逐根 `增加原始K线`** 那条路径（每根过一次 PyO3）。
- 原生层耗时含进程启动，所以 2500 根档比绑定层慢约 0.1ms 级，大数据下被计算量掩盖。

## 3. 发现并修复的 parity 缺陷：扩展中枢被误弹

### 现象

50003 根数据下，`中枢<扩展线段>.txt`（`观察者.扩展中枢序列` = `扩展中枢序列组[0]`）：
对照层 129 条，Rust 两侧 128 条；前 91 条（序号 0–90）逐字节一致，之后整体错位 1。

### 定位过程

1. 逐根投喂双端观察者并记录 `扩展中枢` 数量 → **首次分叉在第 36916 根**：Rust 从 92 弹到 91，Python 保持 92。
2. 对比 36915 / 36916 两根的中枢实际状态：
   - 第 36916 根时，扩展线段 **#617 被修正**（武 `1772397300 → 1772385300`），并新增 #618；
   - **Python**：把 #618 追加进该中枢（中枢保留），序列长度 92；
   - **Rust**：把该中枢整体弹出，序列长度 91。
3. 在对照层内复算 Rust 的「成员判定」规则（序号定位 + `ptr_eq`）→ 与 Python 的身份判定**零分歧**，
   排除判定规则本身。
4. 追到 `chanlun/src/algorithm/segment.rs` 的扩展线段裁剪分支：

```rust
// 修复前
let cur = Arc::make_mut(线段序列.last_mut().unwrap());   // ← 强引用>1 时克隆并替换 Arc
```

### 根因

`Arc::make_mut` 在该 Arc 还有其他持有者（某中枢的 `基础序列` 正引用这条扩展线段）时会**克隆并换成新 Arc**，
于是「扩展线段序列里的对象」与「中枢里存的对象」不再是同一个。随后中枢的 `_校验合法性`
按对象身份（`Arc::ptr_eq`）在扩展线段序列里找不到它 → 判为失效 → 弹出合法中枢。

`chan.py` 是原地修改（`当前线段.基础序列[:] = 当前线段.基础序列[:3]` + `_武终`），对象身份不变，
所以中枢保留。修复即照此改为走内部可变性原地修改：

```rust
// 修复后
let seg_idx = 线段序列.len() - 1;
let 前三个 = 线段序列[seg_idx].基础序列.read()[..3].to_vec();
*线段序列[seg_idx].基础序列.write() = 前三个;
Self::_武终(&线段序列[seg_idx], 0);
```

其余 4 处 `Arc::make_mut` 都是对**刚创建、强引用数为 1** 的 Arc，不会触发克隆，未改动。

### 验证

| 检查 | 结果 |
|---|---|
| 原生层 `中枢<扩展线段>.txt` | 129 行，与对照层**逐字节一致** |
| 对照层公共文件对比 | **19/19 相同** |
| 三方逐文件 diff（50003 / 2500） | 均「三方产出内容完全一致」 |
| `cargo test --lib` | **207 passed / 1 failed**（失败项为既有的 `youwukuncheng` 失效信号测试，与本次无关） |
| `pytest tests/` | **191 passed / 3 failed / 1 skipped**，失败项与修复前完全相同（跨线程身份 ×2、Signal score ×1） |
| 新增回归测试 | `test_扩展分析_裁剪分支保持对象身份`：改回 `Arc::make_mut` 会变红，修复后通过 |

### 测试盲区（已补上一条）

原测试套件没有覆盖这个点：
- `Test买卖意义双端对比` 只断言 `笔/线段/中枢` 三个序列长度；
- `test_获取扩展中枢_等效` 只比较 `中枢.获取扩展中枢`，从未断言 `观察者.扩展中枢序列`；
- 2500 根数据不触发该分支，所以小数据全绿。

新增的 Rust 单测直接钉住「裁剪分支不得替换 Arc」这一不变量。

## 4. 复现

```bash
# 原生层
cd chanlun && cargo build --release

# 绑定层
python3 -m zipfile -e chanlun-py/target/wheels/chanlun-*.whl benchmarks/.cache/newpkg/

# 两个 Python 层
PYTHONPATH=$PWD/benchmarks/.cache/newpkg python3 benchmarks/three_way_compare.py \
    --nb chanlun-py/tests/btcusd-300-1761327300-1776327900.nb \
    --out benchmarks/.cache/three_way --repeat 1

# 原生层（TMPDIR 决定落盘位置）
TMPDIR=$PWD/benchmarks/.cache/three_way/native \
    chanlun/target/release/chanlun read chanlun-py/tests/btcusd-300-1761327300-1776327900.nb

# 逐文件三方比对
python3 benchmarks/three_way_diff.py --root benchmarks/.cache/three_way

# 回归测试
cd chanlun && cargo test --lib segment::tests::test_扩展分析_裁剪分支保持对象身份
```

原始比对输出见 `three_way_diff.txt`。
