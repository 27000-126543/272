"""
SQLite版本快速演示脚本
无需安装MySQL，直接运行即可体验完整功能
"""
import sys
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).parent))

from models import Base, Company, Transaction
from core.config import config
from core.logger import logger, log_operation
from modules import (
    ERPDataCrawler, MatchingEngine, TicketManager,
    TransferPricingValidator, ReportGenerator,
    AuditManager, QueryService, NotificationService,
    ExceptionTransactionManager
)


def create_sqlite_engine():
    db_path = Path(__file__).parent / "reconciliation_demo.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    return engine


def init_demo_db(engine):
    print("[初始化] 创建数据库表结构...")
    Base.metadata.create_all(bind=engine)

    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()

    try:
        for company_data in config.companies:
            existing = db.query(Company).filter(Company.code == company_data["code"]).first()
            if not existing:
                company = Company(
                    code=company_data["code"],
                    name=company_data["name"],
                    erp_api=company_data.get("erp_api"),
                    financial_contact=f"{company_data['name']}财务"
                )
                db.add(company)
        db.commit()
        print("[初始化] 公司基础数据初始化完成")
    except Exception as e:
        print(f"[错误] 初始化公司数据失败: {str(e)}")
        db.rollback()
    finally:
        db.close()

    return Session


def print_step_header(step_num, total_steps, title):
    print()
    print("=" * 70)
    print(f"【步骤 {step_num}/{total_steps}】{title}")
    print("=" * 70)


def print_result(success, message):
    prefix = "[OK]" if success else "[FAIL]"
    print(f"  {prefix} {message}")


def run_demo():
    print()
    print("+" + "-" * 68 + "+")
    print("|" + " " * 15 + "集团内部关联交易对账与合规管理系统" + " " * 16 + "|")
    print("|" + " " * 22 + "SQLite 快速演示版" + " " * 23 + "|")
    print("+" + "-" * 68 + "+")
    print(f"\n演示开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    engine = create_sqlite_engine()
    Session = init_demo_db(engine)
    db = Session()

    total_steps = 8
    companies = config.companies
    end_date = datetime.now()
    start_date = end_date - timedelta(days=3)

    try:
        print_step_header(1, total_steps, "模拟ERP数据抓取 - 并发获取各子公司交易数据")
        crawler = ERPDataCrawler()

        all_transactions = crawler.crawl_all_companies(
            companies=companies,
            start_date=start_date,
            end_date=end_date,
            count_per_day=10,
            max_workers=3
        )

        batch_size = 500
        for i in range(0, len(all_transactions), batch_size):
            batch = all_transactions[i:i + batch_size]
            trans_objects = [Transaction(**t) for t in batch]
            db.bulk_save_objects(trans_objects)
            db.commit()

        print_result(True, f"成功抓取 {len(companies)} 家子公司数据")
        print_result(True, f"共生成 {len(all_transactions)} 条交易记录（采购/销售/费用分摊）")
        print_result(True, f"交易日期范围: {start_date.strftime('%Y-%m-%d')} ~ {end_date.strftime('%Y-%m-%d')}")

        print_step_header(2, total_steps, "智能匹配引擎 - 自动对账与差异计算")
        matching_engine = MatchingEngine(db)
        matches, batch_no = matching_engine.match_transactions()

        tickets = db.execute(
            text("SELECT COUNT(*) FROM reconciliation_tickets WHERE match_batch_no = :batch"),
            {"batch": batch_no}
        ).scalar() or 0

        print_result(True, f"匹配批次号: {batch_no}")
        print_result(True, f"成功匹配 {len(matches)} 对交易记录")

        if tickets > 0:
            print_result(False, f"生成 {tickets} 个差异工单（差异超阈值）")
            print("    [警告] 差异原因: 交易双方记账金额/时间不一致")
        else:
            print_result(True, "无差异工单，所有交易对账一致")

        print_step_header(3, total_steps, "转让定价校验 - 公允性检查与预警")
        tp_validator = TransferPricingValidator(db)
        tp_checks = tp_validator.validate_by_date_range(
            start_date,
            end_date + timedelta(days=1)
        )
        unfair_count = sum(1 for c in tp_checks if not c.is_fair)

        print_result(True, f"完成 {len(tp_checks)} 笔交易的转让定价校验")
        print_result(True, f"定价合理区间: ±5%（95%~105%）")

        if unfair_count > 0:
            print_result(False, f"发现 {unfair_count} 笔定价异常，已触发预警")
            for c in tp_checks:
                if not c.is_fair:
                    print(f"      - 产品 {c.product_code}: 单价 {float(c.unit_price):.2f}, "
                          f"偏差率 {float(c.deviation_rate):.2%}")
                    print(f"        建议: {c.suggestion}")
                    break
        else:
            print_result(True, "所有交易定价均在合理区间内")

        print_step_header(4, total_steps, "例外交易导入 - 内部借贷利息合规校验")
        exception_manager = ExceptionTransactionManager(db)

        print("\n  [清单] 准备导入以下例外交易（模拟手动Excel导入）:")
        exception_data_list = [
            {
                "source_company_code": "HQ001",
                "target_company_code": "SUB001",
                "transaction_type": "interest",
                "transaction_date": datetime.now() - timedelta(days=5),
                "amount": Decimal("500000.00"),
                "currency": "CNY",
                "description": "Q2内部流动资金贷款利息",
                "contract_no": "LOAN-2026-Q2-001",
                "interest_rate": Decimal("0.065")
            },
            {
                "source_company_code": "HQ001",
                "target_company_code": "SUB002",
                "transaction_type": "interest",
                "transaction_date": datetime.now() - timedelta(days=5),
                "amount": Decimal("800000.00"),
                "currency": "CNY",
                "description": "设备采购专项贷款利息",
                "contract_no": "LOAN-2026-Q2-002",
                "interest_rate": Decimal("0.042")
            },
            {
                "source_company_code": "HQ001",
                "target_company_code": "SUB003",
                "transaction_type": "interest",
                "transaction_date": datetime.now() - timedelta(days=5),
                "amount": Decimal("1200000.00"),
                "currency": "CNY",
                "description": "研发项目贷款利息（利率超标演示）",
                "contract_no": "LOAN-2026-Q2-003",
                "interest_rate": Decimal("0.18")
            },
            {
                "source_company_code": "SUB001",
                "target_company_code": "SUB002",
                "transaction_type": "service_fee",
                "transaction_date": datetime.now() - timedelta(days=3),
                "amount": Decimal("150000.00"),
                "currency": "CNY",
                "description": "IT系统运维服务费分摊",
                "contract_no": "SVC-2026-IT-001"
            }
        ]

        for i, data in enumerate(exception_data_list, 1):
            rate_display = f", 利率: {float(data.get('interest_rate', 0)):.2%}" if data.get("interest_rate") else ""
            print(f"    {i}. {data['source_company_code']} -> {data['target_company_code']} "
                  f"| 金额: {float(data['amount']):,.2f}元{rate_display}")

        print("\n  [校验] 系统自动合规校验中（利率合理区间: 3% ~ 15%）...")

        success_count = 0
        fail_count = 0
        for data in exception_data_list:
            try:
                exception = exception_manager.create_manual_exception(data, created_by="demo_admin")
                if exception.is_compliant:
                    print_result(True, f"交易 {exception.exception_no} 校验通过 - "
                                     f"{exception.compliance_remark}")
                    success_count += 1
                    voucher = db.execute(
                        text("SELECT * FROM electronic_vouchers WHERE source_id = :id AND source_type = 'exception'"),
                        {"id": exception.id}
                    ).fetchone()
                    if voucher:
                        print(f"       [凭证] 自动生成电子凭证: {voucher.voucher_no}")
                else:
                    print_result(False, f"交易 {exception.exception_no} 校验不通过 - "
                                        f"{exception.compliance_remark}")
                    fail_count += 1
            except Exception as e:
                print_result(False, f"交易处理失败: {str(e)}")
                fail_count += 1

        print(f"\n  [统计] 例外交易导入结果: 成功 {success_count} 笔, 不合规 {fail_count} 笔")

        print_step_header(5, total_steps, "月度报表生成 - Excel/PDF/趋势图")
        report_generator = ReportGenerator(db)
        now = datetime.now()

        for company in companies[:2]:
            report = report_generator.generate_monthly_report(
                company["code"], now.year, now.month
            )
            excel_path = report_generator.export_to_excel(report)
            print_result(True, f"{company['name']} Excel报表: {Path(excel_path).name}")

            try:
                chart_path = report_generator.generate_trend_chart(company["code"], months=3)
                pdf_path = report_generator.export_to_pdf(report, chart_path)
                print_result(True, f"{company['name']} PDF报表: {Path(pdf_path).name}")
            except Exception as e:
                print_result(False, f"PDF生成: {str(e)}")

        print(f"\n  [说明] 报表包含指标: 总交易笔数/金额、匹配率、平均差异率、调整次数、定价预警数等")

        print_step_header(6, total_steps, "历史记录查询 - 多维度筛选与批量导出")
        query_service = QueryService(db)

        print("\n  [查询] 条件: 来源公司=HQ001, 最近3天")
        transactions = query_service.query_transactions(
            start_date=start_date,
            end_date=end_date + timedelta(days=1),
            source_company=companies[0]["code"]
        )

        export_path = query_service.export_transactions(transactions, format="xlsx")
        print_result(True, f"查询到 {len(transactions)} 条交易记录")
        print_result(True, f"已批量导出到: {Path(export_path).name}")

        print("\n  [查询] 条件: 交易类型=interest（例外交易）")
        exceptions = exception_manager.get_exception_transactions(
            start_date=start_date - timedelta(days=10),
            end_date=end_date + timedelta(days=1)
        )
        print_result(True, f"查询到 {len(exceptions)} 条例外交易记录")

        print_step_header(7, total_steps, "工单处理与审计 - 自动升级与专项审计")
        ticket_manager = TicketManager(db)
        pending_tickets = ticket_manager.get_tickets_by_status("pending")
        print_result(True, f"当前待处理工单数: {len(pending_tickets)}")

        if pending_tickets:
            ticket = pending_tickets[0]
            print(f"\n  [模拟] 双方财务确认工单 {ticket.ticket_no}:")
            print(f"     - 来源公司 {ticket.source_company_code} 财务确认中...")
            ticket_manager.confirm_ticket(
                ticket.ticket_no,
                confirmer=f"{ticket.source_company_code}_财务_张经理",
                company_code=ticket.source_company_code
            )
            print(f"     - 目标公司 {ticket.target_company_code} 财务确认中...")
            ticket_manager.confirm_ticket(
                ticket.ticket_no,
                confirmer=f"{ticket.target_company_code}_财务_李主管",
                company_code=ticket.target_company_code,
                adjustment_amount=Decimal("100.00"),
                adjustment_remark="尾差调整，双方确认一致"
            )
            print_result(True, f"工单 {ticket.ticket_no} 已完成双方确认，电子凭证已自动生成")
        else:
            print("  [信息] 当前无待处理工单")

        print("\n  [检查] 超期工单并自动升级（演示）:")
        escalated = ticket_manager.check_and_escalate_overdue()
        if escalated > 0:
            print_result(False, f"发现 {escalated} 个超期工单，已自动升级至集团财务总监")
        else:
            print_result(True, "无超期工单")

        audit_manager = AuditManager(db)
        audits = audit_manager.check_and_trigger_audits()
        if audits:
            print_result(False, f"触发 {len(audits)} 项专项审计任务")
            for audit in audits:
                print(f"      - {audit.audit_no}: {audit.trigger_reason}")
        else:
            print_result(True, "暂未触发专项审计（无连续3月差异率超标公司）")

        print_step_header(8, total_steps, "预警推送演示 - 企业微信群通知")
        print("\n  [推送] 模拟异常预警推送至企业微信群...")
        print("  (注: 演示环境使用控制台输出替代真实Webhook调用)")

        notification = NotificationService(db)

        print("\n  +-----------------------------------------------------------------+")
        print("  |  【企业微信群机器人消息推送】                                    |")
        print("  +-----------------------------------------------------------------+")

        daily_msg = f"今日共处理{len(all_transactions)}笔交易，生成{len(matches)}条匹配记录，{tickets}个差异工单"

        alert_messages = [
            {
                "type": "转让定价异常",
                "title": "[警告] 转让定价偏离预警",
                "message": "深圳子公司P003产品Q2均价偏离行业基准12.5%，建议重新核定内部转移价格",
                "severity": "warning",
                "metadata": {"company": "SUB004", "product": "P003", "deviation": "12.5%"}
            },
            {
                "type": "工单超时升级",
                "title": "[高危] 对账工单超时升级",
                "message": "工单TKT-DEMO001已超时24小时未处理，已升级至集团财务总监",
                "severity": "high",
                "metadata": {"ticket_no": "TKT-DEMO001", "companies": "SUB001<->SUB002"}
            },
            {
                "type": "每日对账完成",
                "title": "[信息] 每日对账任务完成",
                "message": daily_msg,
                "severity": "info",
                "metadata": {"date": datetime.now().strftime("%Y-%m-%d")}
            }
        ]

        for i, alert in enumerate(alert_messages, 1):
            severity_label = "[高危]" if alert["severity"] == "high" else "[警告]" if alert["severity"] == "warning" else "[信息]"
            print(f"  |  [{i}] {alert['title']}")
            print(f"  |      级别: {severity_label}")
            print(f"  |      内容: {alert['message']}")
            print(f"  |      元数据: {alert['metadata']}")
            if i < len(alert_messages):
                print("  |                                                                 |")

            notification.send_alert(
                alert_type=alert["type"],
                title=alert["title"],
                message=alert["message"],
                severity=alert["severity"],
                metadata=alert["metadata"]
            )

        print("  +-----------------------------------------------------------------+")
        print_result(True, f"已推送 {len(alert_messages)} 条预警通知至企业微信群")

        print("\n" + "+" + "-" * 68 + "+")
        print("|" + " " * 28 + "演示完成！" + " " * 29 + "|")
        print("+" + "-" * 68 + "+")
        print(f"\n生成的文件位于:")
        print(f"   [数据库] SQLite数据库: {Path('reconciliation_demo.db').absolute()}")
        print(f"   [报表] 报表目录:     {(Path(__file__).parent / 'reports').absolute()}")
        print(f"   [导出] 导出目录:     {(Path(__file__).parent / 'exports').absolute()}")
        print(f"   [日志] 日志目录:     {(Path(__file__).parent / 'logs').absolute()}")
        print(f"\n演示结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("\n[提示] 运行 python main.py scheduler 可启动定时任务调度器")

    except Exception as e:
        print(f"\n[错误] 演示执行失败: {str(e)}")
        import traceback
        traceback.print_exc()
        db.rollback()
    finally:
        db.close()


if __name__ == "__main__":
    run_demo()
