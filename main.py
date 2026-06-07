import sys
from datetime import datetime, timedelta
from pathlib import Path
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import text
from core import engine, get_db_session, config, logger, log_operation
from core.database import Base
from models import Company, Transaction
from modules import (
    ERPDataCrawler, MatchingEngine, TicketManager,
    TransferPricingValidator, ReportGenerator,
    AuditManager, NotificationService, QueryService
)


def init_database():
    logger.info("初始化数据库...")

    with engine.connect() as conn:
        db_name = config.database["database"]
        conn.execute(text(f"CREATE DATABASE IF NOT EXISTS {db_name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
        conn.commit()

    Base.metadata.create_all(bind=engine)
    logger.info("数据库表结构创建完成")

    db = get_db_session()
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
        logger.info("公司基础数据初始化完成")
    except Exception as e:
        logger.error(f"初始化公司数据失败: {str(e)}")
        db.rollback()
    finally:
        db.close()


def daily_crawl_and_match():
    logger.info("=" * 60)
    logger.info("开始执行每日自动抓取与对账任务")
    logger.info("=" * 60)

    db = get_db_session()
    try:
        crawler = ERPDataCrawler()
        companies = config.companies

        start_date = datetime.now() - timedelta(days=1)
        end_date = datetime.now()

        all_transactions = crawler.crawl_all_companies(
            companies=companies,
            start_date=start_date,
            end_date=end_date,
            count_per_day=20,
            max_workers=5
        )

        batch_size = config.system["batch_size"]
        for i in range(0, len(all_transactions), batch_size):
            batch = all_transactions[i:i + batch_size]
            trans_objects = [Transaction(**t) for t in batch]
            db.bulk_save_objects(trans_objects)
            db.commit()
            logger.info(f"已保存 {min(i + batch_size, len(all_transactions))}/{len(all_transactions)} 条交易数据")

        log_operation("daily_crawl", "system", f"每日抓取完成，共 {len(all_transactions)} 条记录")

        matching_engine = MatchingEngine(db)
        matches, batch_no = matching_engine.match_transactions()

        notification = NotificationService(db)
        ticket_count = db.execute(
            text("SELECT COUNT(*) FROM reconciliation_tickets WHERE match_batch_no = :batch"),
            {"batch": batch_no}
        ).scalar()

        if ticket_count and ticket_count > 0:
            notification.send_alert(
                alert_type="reconciliation_ticket",
                title="对账差异预警",
                message=f"今日对账生成 {ticket_count} 个差异工单，请相关财务人员及时处理",
                severity="warning",
                metadata={"batch_no": batch_no, "ticket_count": ticket_count}
            )

        tp_validator = TransferPricingValidator(db)
        tp_validator.validate_by_date_range(start_date, end_date)

        logger.info("每日自动抓取与对账任务完成")

    except Exception as e:
        logger.error(f"每日任务执行失败: {str(e)}")
        db.rollback()
    finally:
        db.close()


def check_overdue_tickets():
    logger.info("检查超期工单...")
    db = get_db_session()
    try:
        ticket_manager = TicketManager(db)
        escalated_count = ticket_manager.check_and_escalate_overdue()

        if escalated_count > 0:
            notification = NotificationService(db)
            notification.send_alert(
                alert_type="ticket_escalation",
                title="工单超时升级通知",
                message=f"已有 {escalated_count} 个对账工单超时未处理，已升级至集团财务总监",
                severity="high"
            )

        logger.info(f"超期工单检查完成，升级 {escalated_count} 个工单")

    except Exception as e:
        logger.error(f"检查超期工单失败: {str(e)}")
    finally:
        db.close()


def monthly_report_generation():
    logger.info("=" * 60)
    logger.info("开始执行月度报表生成任务")
    logger.info("=" * 60)

    db = get_db_session()
    try:
        now = datetime.now()
        last_month = now.replace(day=1) - timedelta(days=1)
        report_year = last_month.year
        report_month = last_month.month

        report_generator = ReportGenerator(db)
        reports = report_generator.generate_all_reports(report_year, report_month)

        for report in reports:
            try:
                excel_path = report_generator.export_to_excel(report)
                chart_path = report_generator.generate_trend_chart(report.company_code, months=6)
                pdf_path = report_generator.export_to_pdf(report, chart_path)
                logger.info(f"公司 {report.company_code} 报表已生成: {excel_path}, {pdf_path}")
            except Exception as e:
                logger.error(f"生成公司 {report.company_code} 报表文件失败: {str(e)}")

        audit_manager = AuditManager(db)
        triggered_audits = audit_manager.check_and_trigger_audits()

        if triggered_audits:
            notification = NotificationService(db)
            for audit in triggered_audits:
                notification.send_alert(
                    alert_type="audit_triggered",
                    title="专项审计触发通知",
                    message=f"公司 {audit.company_code} 触发专项审计，原因: {audit.trigger_reason}",
                    severity="high",
                    metadata={"audit_no": audit.audit_no}
                )

        notification = NotificationService(db)
        notification.send_alert(
            alert_type="monthly_report",
            title="月度关联交易报表已生成",
            message=f"{report_year}年{report_month}月关联交易对账报表已生成，共 {len(reports)} 家公司",
            severity="info"
        )

        logger.info("月度报表生成任务完成")

    except Exception as e:
        logger.error(f"月度报表生成失败: {str(e)}")
    finally:
        db.close()


def start_scheduler():
    scheduler = BlockingScheduler(timezone="Asia/Shanghai")

    scheduler.add_job(
        daily_crawl_and_match,
        CronTrigger(
            hour=int(config.scheduler["daily_crawl_time"].split(":")[0]),
            minute=int(config.scheduler["daily_crawl_time"].split(":")[1])
        ),
        id="daily_crawl",
        name="每日数据抓取与对账",
        replace_existing=True
    )

    scheduler.add_job(
        check_overdue_tickets,
        IntervalTrigger(minutes=config.scheduler["check_overdue_interval_minutes"]),
        id="check_overdue",
        name="检查超期工单",
        replace_existing=True
    )

    scheduler.add_job(
        monthly_report_generation,
        CronTrigger(
            day=config.scheduler["monthly_report_day"],
            hour=int(config.scheduler["monthly_report_time"].split(":")[0]),
            minute=int(config.scheduler["monthly_report_time"].split(":")[1])
        ),
        id="monthly_report",
        name="月度报表生成",
        replace_existing=True
    )

    logger.info("调度器已启动，定时任务:")
    for job in scheduler.get_jobs():
        logger.info(f"  - {job.name}: {job.trigger}")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("调度器已停止")


def run_demo():
    logger.info("=" * 60)
    logger.info("运行演示模式 - 生成示例数据并执行完整流程")
    logger.info("=" * 60)

    db = get_db_session()
    try:
        crawler = ERPDataCrawler()
        companies = config.companies

        end_date = datetime.now()
        start_date = end_date - timedelta(days=3)

        all_transactions = crawler.crawl_all_companies(
            companies=companies,
            start_date=start_date,
            end_date=end_date,
            count_per_day=15,
            max_workers=5
        )

        batch_size = config.system["batch_size"]
        for i in range(0, len(all_transactions), batch_size):
            batch = all_transactions[i:i + batch_size]
            trans_objects = [Transaction(**t) for t in batch]
            db.bulk_save_objects(trans_objects)
            db.commit()

        logger.info(f"演示数据生成完成，共 {len(all_transactions)} 条交易记录")

        matching_engine = MatchingEngine(db)
        matches, batch_no = matching_engine.match_transactions()
        logger.info(f"匹配完成，生成 {len(matches)} 条匹配记录，批次号: {batch_no}")

        tp_validator = TransferPricingValidator(db)
        tp_checks = tp_validator.validate_by_date_range(start_date, end_date + timedelta(days=1))
        unfair_count = sum(1 for c in tp_checks if not c.is_fair)
        logger.info(f"转让定价校验完成，共 {len(tp_checks)} 笔，{unfair_count} 笔存在定价异常")

        report_generator = ReportGenerator(db)
        now = datetime.now()
        report = report_generator.generate_monthly_report(companies[0]["code"], now.year, now.month)
        excel_path = report_generator.export_to_excel(report)
        chart_path = report_generator.generate_trend_chart(companies[0]["code"], months=3)
        pdf_path = report_generator.export_to_pdf(report, chart_path)

        logger.info(f"演示报表已生成:")
        logger.info(f"  Excel: {excel_path}")
        logger.info(f"  趋势图: {chart_path}")
        logger.info(f"  PDF: {pdf_path}")

        query_service = QueryService(db)
        transactions = query_service.query_transactions(
            start_date=start_date,
            end_date=end_date + timedelta(days=1),
            source_company=companies[0]["code"]
        )
        export_path = query_service.export_transactions(transactions, format="xlsx")
        logger.info(f"交易记录已导出: {export_path}")

        logger.info("=" * 60)
        logger.info("演示流程执行完成！")
        logger.info("=" * 60)

    except Exception as e:
        logger.error(f"演示执行失败: {str(e)}")
        import traceback
        traceback.print_exc()
        db.rollback()
    finally:
        db.close()


def main():
    logger.info("=" * 60)
    logger.info("集团内部关联交易对账与合规管理系统")
    logger.info("=" * 60)

    init_database()

    if len(sys.argv) > 1:
        command = sys.argv[1].lower()

        if command == "demo":
            run_demo()
        elif command == "scheduler":
            start_scheduler()
        elif command == "daily":
            daily_crawl_and_match()
        elif command == "monthly":
            monthly_report_generation()
        elif command == "check-overdue":
            check_overdue_tickets()
        elif command == "init":
            logger.info("数据库初始化完成")
        else:
            print("用法: python main.py [demo|scheduler|daily|monthly|check-overdue|init]")
            print("  demo       - 运行演示模式")
            print("  scheduler  - 启动调度器")
            print("  daily      - 执行每日任务")
            print("  monthly    - 执行月度报表")
            print("  check-overdue - 检查超期工单")
            print("  init       - 仅初始化数据库")
    else:
        print("用法: python main.py [demo|scheduler|daily|monthly|check-overdue|init]")
        print("\n首次运行请先执行: python main.py init")
        print("运行演示: python main.py demo")


if __name__ == "__main__":
    main()
