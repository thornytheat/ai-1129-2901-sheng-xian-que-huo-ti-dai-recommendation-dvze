# 生鲜缺货替代推荐的深度登记

- 领域：AI/ML - 搜索与推荐
- 规模：小型
- 使用者与场景：前置仓客服接手早餐订单缺货任务，复核可送候选后在订单待确认栏登记替代方案。

## 功能模块

| 模块 | 使用者动作 | 入口 | 核心文件 | 测试 |
|---|---|---|---|---|
| M1 缺货行与规格解析 | 读取订单缺货行并定位原始规格 | `freshbasket.sku_intent.service.run` | `src/freshbasket/sku_intent/contracts.py` `src/freshbasket/sku_intent/segments.py` `src/freshbasket/sku_intent/service.py` | `tests/test_sku_intent.py` |
| M2 前置仓事实快照 | 回放接单时可见的作业库存 | `freshbasket.shelf_snapshot.service.run` | `src/freshbasket/shelf_snapshot/contracts.py` `src/freshbasket/shelf_snapshot/history.py` `src/freshbasket/shelf_snapshot/service.py` | `tests/test_shelf_snapshot.py` |
| M3 商品词与同用途召回 | 核对检索命中与替代用途 | `freshbasket.substitute_recall.service.run` | `src/freshbasket/substitute_recall/contracts.py` `src/freshbasket/substitute_recall/channels.py` `src/freshbasket/substitute_recall/service.py` | `tests/test_substitute_recall.py` |
| M4 冷链与过敏原放行 | 检查可售、过敏、温层、有效期和多件金额 | `freshbasket.coldchain_gate.service.run` | `src/freshbasket/coldchain_gate/contracts.py` `src/freshbasket/coldchain_gate/restrictions.py` `src/freshbasket/coldchain_gate/service.py` | `tests/test_coldchain_gate.py` |
| M5 替换接受率与品牌打散 | 比较去偏接受率与替换总金额 | `freshbasket.cart_reranking.service.run` | `src/freshbasket/cart_reranking/contracts.py` `src/freshbasket/cart_reranking/acceptance.py` `src/freshbasket/cart_reranking/service.py` | `tests/test_cart_reranking.py` |
| M6 替代任务证据单 | 检查召回折损、闸口原因和人工接续状态 | `freshbasket.basket_audit.service.run` | `src/freshbasket/basket_audit/contracts.py` `src/freshbasket/basket_audit/reconciliation.py` `src/freshbasket/basket_audit/service.py` | `tests/test_basket_audit.py` |

## 陷阱登记

| TRAP | 现象 | 朴素实现会怎样 | 本项目处理 | 处理位置 | 测试 |
|---|---|---|---|---|---|
| TRAP-45 | 全角规格与组合重音混排 | 规范词索引误切原页面 | 保留原字符区间 | `src/freshbasket/sku_intent/segments.py` | `tests/test_sku_intent.py::test_normalized_offsets` |
| TRAP-42 | 回放结束后收到旧库存补录 | 偷读未来库存 | 记录时间和生效时间均须可见 | `src/freshbasket/shelf_snapshot/history.py` | `tests/test_shelf_snapshot.py::test_late_backfill_excluded` |
| TRAP-50 | 商品词检索与用途分数范围不同 | 直接相加时单路垄断 | 按各路名次融合 | `src/freshbasket/substitute_recall/channels.py` | `tests/test_substitute_recall.py::test_heterogeneous_scores` |
| TRAP-53 | 同一候选与其他规模请求拼到一批 | 使用候选集合统计改变单项值 | 历史接受率和限额独立计算 | `src/freshbasket/cart_reranking/acceptance.py` | `tests/test_cart_reranking.py::test_no_sibling_pool_statistics` |
| TRAP-43 | 空标注与全负标注 | 分母为零或误报满分 | 返回两种不可计分状态 | `src/freshbasket/basket_audit/reconciliation.py` | `tests/test_basket_audit.py::test_empty_and_no_positive_are_distinct` |
| TRAP-25 | 同一库存时间与版本发生冲突 | 由输入顺序决定库存 | 按 SKU 隔离冲突版本 | `src/freshbasket/shelf_snapshot/history.py` | `tests/test_shelf_snapshot.py::test_same_revision_disagreement` |
| TRAP-23 | 距离过期恰等于最低剩余期限 | 端点被加入可售 | 末端排除候选 | `src/freshbasket/coldchain_gate/restrictions.py` | `tests/test_coldchain_gate.py::test_exact_expiry_boundary` |
| TRAP-19 | 同一 SKU 多个硬闸命中 | 只保留最后一个原因 | 保留固定业务顺序的全部原因 | `src/freshbasket/coldchain_gate/restrictions.py` | `tests/test_coldchain_gate.py::test_multireason_priority` |

## 对账与不变量

阶段结果可按候选标识追溯到样例记录。固定输入和场景重复执行时，结果标识、顺序及原因码保持一致。
