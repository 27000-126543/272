# 集团内部关联交易对账与合规管理系统

企业级自动化集团内部关联交易对账与合规管理平台，支持数百家子公司每日数十万条交易的高并发处理。

## 核心功能

### 1. 自动数据抓取
- 每日定时从各子公司ERP、财务系统抓取内部交易数据
- 支持采购、销售、费用分摊等多种交易类型
- 并发抓取，支持高吞吐量处理

### 2. 智能匹配与差异计算
- 按交易对手、币种、交易类型自动匹配
- 实时计算差异金额和差异率
- 差异超阈值自动触发工单流程

### 3. 对账工单管理
- 差异超1%或等值10万自动生成对账工单
- 自动分配双方财务人员限期24小时确认
- 超时未处理自动升级至集团财务总监
- 支持调整金额和备注说明

### 4. 转让定价公允性校验
- 按可比非受控价格法校验定价合理性
- 偏离合理区间(±5%)自动触发预警
- 智能建议调整价格区间

### 5. 例外交易处理
- 支持手动导入例外交易（内部借贷利息等）
- 自动校验合规性
- 自动生成电子凭证

### 6. 月度报表生成
- 每月1号自动汇总各公司关联交易数据
- 生成带对比趋势的PDF和Excel报告
- 包含差异率、调整次数、预警数量等关键指标

### 7. 专项审计触发
- 连续三月差异率超5%自动发起专项审计
- 自动分配审计师并生成检查清单
- 包含交易真实性、定价合理性、账务处理、合规性等检查维度

### 8. 查询与导出
- 按交易日期、对手公司、交易类型组合查询
- 支持批量导出Excel/CSV格式
- 灵活的多维度筛选条件

### 9. 日志与预警
- 所有操作记录详细审计日志
- 异常预警实时推送到企业微信群
- 支持多渠道通知

## 技术架构

```
项目根目录/
├── core/                    # 核心基础设施
│   ├── __init__.py
│   ├── config.py           # 配置管理
│   ├── database.py         # 数据库连接池
│   └── logger.py           # 日志系统
├── models/                  # 数据模型
│   ├── __init__.py
│   └── models.py           # 12张核心数据表
├── modules/                 # 业务模块
│   ├── __init__.py
│   ├── data_crawler.py     # 数据抓取模块
│   ├── matching_engine.py  # 匹配与差异计算引擎
│   ├── ticket_manager.py   # 工单管理
│   ├── transfer_pricing.py # 转让定价校验
│   ├── exception_manager.py# 例外交易处理
│   ├── report_generator.py # 报表生成
│   ├── audit_manager.py    # 审计管理
│   ├── query_service.py    # 查询与导出
│   └── notification_service.py # 通知推送
├── reports/                 # 报表输出目录
├── exports/                 # 数据导出目录
├── logs/                    # 日志目录
├── config.yaml             # 系统配置文件
├── requirements.txt        # Python依赖
├── main.py                 # 主程序入口
└── demo_sqlite.py          # SQLite快速演示脚本
```

## 数据库设计

核心数据表：
- `companies` - 子公司信息
- `transactions` - 交易数据（支持高并发索引）
- `reconciliation_matches` - 对账匹配记录
- `reconciliation_tickets` - 对账工单
- `transfer_pricing_checks` - 转让定价校验
- `exception_transactions` - 例外交易
- `electronic_vouchers` - 电子凭证
- `monthly_reports` - 月度报表
- `audit_tasks` - 审计任务
- `operation_logs` - 操作日志
- `alert_notifications` - 预警通知

## 快速开始

### 方式一：SQLite演示版（推荐，无需额外安装）

```bash
# 安装依赖
pip install -r requirements.txt

# 运行演示
python demo_sqlite.py
```

### 方式二：MySQL生产版

1. 修改 `config.yaml` 中的数据库配置

2. 初始化数据库：
```bash
python main.py init
```

3. 运行演示：
```bash
python main.py demo
```

4. 启动定时调度器：
```bash
python main.py scheduler
```

## 使用命令

| 命令 | 说明 |
|------|------|
| `python main.py init` | 初始化数据库 |
| `python main.py demo` | 运行完整演示流程 |
| `python main.py scheduler` | 启动定时任务调度器 |
| `python main.py daily` | 手动执行每日对账任务 |
| `python main.py monthly` | 手动执行月度报表 |
| `python main.py check-overdue` | 检查超期工单 |
| `python demo_sqlite.py` | SQLite演示版 |

## 配置说明

主要配置项（config.yaml）：

```yaml
reconciliation:
  difference_rate_threshold: 0.01      # 差异率阈值1%
  difference_amount_threshold: 100000  # 差异金额阈值10万
  confirmation_timeout_hours: 24       # 确认超时时间

transfer_pricing:
  reasonable_range_low: 0.95   # 定价区间下限
  reasonable_range_high: 1.05  # 定价区间上限

audit:
  consecutive_months_threshold: 3    # 连续月数
  difference_rate_trigger: 0.05      # 触发审计差异率
```

## 高并发优化

- 数据库连接池配置（默认50连接，最大100溢出）
- 批量数据插入（每批1000条）
- 多线程并发抓取
- 优化的索引设计
- 读写分离支持

## 扩展开发

### 添加新的交易类型
在 `models/models.py` 中扩展交易类型字段，并在匹配引擎中添加对应逻辑。

### 接入真实ERP系统
修改 `modules/data_crawler.py` 中的 `MockERPDataSource` 为真实的API调用。

### 自定义通知渠道
在 `modules/notification_service.py` 中添加新的通知方式。
