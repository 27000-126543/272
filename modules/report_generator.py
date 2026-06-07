import uuid
import os
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Dict, Optional
from pathlib import Path
import pandas as pd
import numpy as np
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from core.config import config
from core.logger import logger, log_operation
from models import (
    MonthlyReport, Transaction, ReconciliationTicket,
    TransferPricingCheck, ReconciliationMatch
)


class ReportGenerator:
    def __init__(self, db: Session):
        self.db = db
        self.report_dir = Path(__file__).parent.parent / "reports"
        self.report_dir.mkdir(exist_ok=True)

        self._setup_chinese_font()

    def _setup_chinese_font(self):
        try:
            plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial Unicode MS"]
            plt.rcParams["axes.unicode_minus"] = False
        except:
            pass

    def generate_monthly_report(self, company_code: str, year: int, month: int) -> MonthlyReport:
        logger.info(f"生成 {year}年{month}月 公司 {company_code} 的月度报表")

        start_date = datetime(year, month, 1)
        if month == 12:
            end_date = datetime(year + 1, 1, 1)
        else:
            end_date = datetime(year, month + 1, 1)

        report_no = f"RPT-{year}{month:02d}-{company_code}-{uuid.uuid4().hex[:6].upper()}"

        transactions = self.db.query(Transaction).filter(
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date < end_date,
            (Transaction.source_company_code == company_code) |
            (Transaction.target_company_code == company_code)
        ).all()

        total_transactions = len(transactions)
        total_amount = sum((t.amount for t in transactions), Decimal("0"))

        matches = self.db.query(ReconciliationMatch).filter(
            ReconciliationMatch.match_date >= start_date,
            ReconciliationMatch.match_date < end_date,
            (ReconciliationMatch.source_company_code == company_code) |
            (ReconciliationMatch.target_company_code == company_code)
        ).all()

        matched_count = len(matches)
        unmatched_count = max(0, total_transactions - matched_count)

        if matches:
            diff_rates = [float(m.difference_rate) for m in matches]
            avg_difference_rate = Decimal(str(np.mean(diff_rates)))
            max_difference_rate = Decimal(str(np.max(diff_rates)))
        else:
            avg_difference_rate = Decimal("0")
            max_difference_rate = Decimal("0")

        tickets = self.db.query(ReconciliationTicket).filter(
            ReconciliationTicket.created_at >= start_date,
            ReconciliationTicket.created_at < end_date,
            (ReconciliationTicket.source_company_code == company_code) |
            (ReconciliationTicket.target_company_code == company_code)
        ).all()

        ticket_count = len(tickets)
        ticket_resolved_count = sum(1 for t in tickets if t.status == "confirmed")
        adjustment_count = sum(1 for t in tickets if t.adjustment_amount)
        adjustment_total = sum((t.adjustment_amount or Decimal("0") for t in tickets), Decimal("0"))

        tp_warnings = self.db.query(TransferPricingCheck).filter(
            TransferPricingCheck.checked_at >= start_date,
            TransferPricingCheck.checked_at < end_date,
            TransferPricingCheck.is_fair == 0,
            (TransferPricingCheck.source_company_code == company_code) |
            (TransferPricingCheck.target_company_code == company_code)
        ).count()

        existing_report = self.db.query(MonthlyReport).filter(
            MonthlyReport.company_code == company_code,
            MonthlyReport.report_year == year,
            MonthlyReport.report_month == month
        ).first()

        if existing_report:
            report = existing_report
            report.total_transactions = total_transactions
            report.total_amount = total_amount
            report.matched_count = matched_count
            report.unmatched_count = unmatched_count
            report.avg_difference_rate = avg_difference_rate
            report.max_difference_rate = max_difference_rate
            report.adjustment_count = adjustment_count
            report.adjustment_total_amount = adjustment_total
            report.transfer_pricing_warnings = tp_warnings
            report.ticket_count = ticket_count
            report.ticket_resolved_count = ticket_resolved_count
            report.generated_at = datetime.now()
        else:
            report = MonthlyReport(
                report_no=report_no,
                company_code=company_code,
                report_year=year,
                report_month=month,
                total_transactions=total_transactions,
                total_amount=total_amount,
                matched_count=matched_count,
                unmatched_count=unmatched_count,
                avg_difference_rate=avg_difference_rate,
                max_difference_rate=max_difference_rate,
                adjustment_count=adjustment_count,
                adjustment_total_amount=adjustment_total,
                transfer_pricing_warnings=tp_warnings,
                ticket_count=ticket_count,
                ticket_resolved_count=ticket_resolved_count,
                generated_at=datetime.now()
            )
            self.db.add(report)

        self.db.commit()

        log_operation(
            "generate_monthly_report",
            "system",
            f"生成 {year}年{month}月 公司 {company_code} 月度报表",
            company_code=company_code
        )

        return report

    def generate_all_reports(self, year: int, month: int) -> List[MonthlyReport]:
        companies = config.companies
        reports = []

        for company in companies:
            try:
                report = self.generate_monthly_report(company["code"], year, month)
                reports.append(report)
            except Exception as e:
                logger.error(f"生成公司 {company['code']} 报表失败: {str(e)}")

        return reports

    def export_to_excel(self, report: MonthlyReport, output_path: Optional[str] = None) -> str:
        if not output_path:
            output_path = str(self.report_dir / f"{report.report_no}.xlsx")

        company = config.get_company_by_code(report.company_code)
        company_name = company["name"] if company else report.company_code

        with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
            summary_data = {
                "项目": [
                    "公司代码", "公司名称", "报告年度", "报告月份",
                    "总交易笔数", "总交易金额", "已匹配笔数", "未匹配笔数",
                    "平均差异率", "最大差异率",
                    "对账工单数", "已解决工单数",
                    "价格调整次数", "调整总金额",
                    "转让定价预警数"
                ],
                "数值": [
                    report.company_code, company_name, report.report_year, report.report_month,
                    report.total_transactions, float(report.total_amount),
                    report.matched_count, report.unmatched_count,
                    f"{float(report.avg_difference_rate):.2%}" if report.avg_difference_rate else "N/A",
                    f"{float(report.max_difference_rate):.2%}" if report.max_difference_rate else "N/A",
                    report.ticket_count, report.ticket_resolved_count,
                    report.adjustment_count, float(report.adjustment_total_amount),
                    report.transfer_pricing_warnings
                ]
            }
            df_summary = pd.DataFrame(summary_data)
            df_summary.to_excel(writer, sheet_name="汇总", index=False)

            start_date = datetime(report.report_year, report.report_month, 1)
            if report.report_month == 12:
                end_date = datetime(report.report_year + 1, 1, 1)
            else:
                end_date = datetime(report.report_year, report.report_month + 1, 1)

            transactions = self.db.query(Transaction).filter(
                Transaction.transaction_date >= start_date,
                Transaction.transaction_date < end_date,
                (Transaction.source_company_code == report.company_code) |
                (Transaction.target_company_code == report.company_code)
            ).all()

            if transactions:
                trans_data = [{
                    "交易编号": t.transaction_no,
                    "交易类型": t.transaction_type,
                    "交易日期": t.transaction_date.strftime("%Y-%m-%d"),
                    "来源公司": t.source_company_code,
                    "目标公司": t.target_company_code,
                    "金额": float(t.amount),
                    "币种": t.currency,
                    "状态": t.status
                } for t in transactions]
                df_trans = pd.DataFrame(trans_data)
                df_trans.to_excel(writer, sheet_name="交易明细", index=False)

            tickets = self.db.query(ReconciliationTicket).filter(
                ReconciliationTicket.created_at >= start_date,
                ReconciliationTicket.created_at < end_date,
                (ReconciliationTicket.source_company_code == report.company_code) |
                (ReconciliationTicket.target_company_code == report.company_code)
            ).all()

            if tickets:
                ticket_data = [{
                    "工单编号": t.ticket_no,
                    "来源公司": t.source_company_code,
                    "目标公司": t.target_company_code,
                    "交易类型": t.transaction_type,
                    "差异金额": float(t.total_difference),
                    "差异率": f"{float(t.difference_rate):.2%}",
                    "状态": t.status,
                    "截止时间": t.deadline.strftime("%Y-%m-%d %H:%M"),
                    "是否升级": "是" if t.escalated else "否"
                } for t in tickets]
                df_tickets = pd.DataFrame(ticket_data)
                df_tickets.to_excel(writer, sheet_name="对账工单", index=False)

        logger.info(f"Excel报表已导出: {output_path}")
        return output_path

    def generate_trend_chart(self, company_code: str, months: int = 6) -> str:
        end_date = datetime.now()
        start_date = end_date - timedelta(days=months * 30)

        reports = self.db.query(MonthlyReport).filter(
            MonthlyReport.company_code == company_code,
            MonthlyReport.generated_at >= start_date
        ).order_by(MonthlyReport.report_year, MonthlyReport.report_month).all()

        if not reports:
            return ""

        periods = [f"{r.report_year}-{r.report_month:02d}" for r in reports]
        diff_rates = [float(r.avg_difference_rate) * 100 if r.avg_difference_rate else 0 for r in reports]
        transaction_counts = [r.total_transactions for r in reports]

        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 8))

        ax1.plot(periods, diff_rates, marker="o", linewidth=2, color="#2E86AB")
        ax1.set_title(f"{company_code} 近{months}个月差异率趋势", fontsize=12)
        ax1.set_ylabel("差异率 (%)")
        ax1.grid(True, alpha=0.3)
        for i, v in enumerate(diff_rates):
            ax1.text(i, v + 0.02, f"{v:.2f}%", ha="center")

        ax2.bar(periods, transaction_counts, color="#A23B72", alpha=0.7)
        ax2.set_title(f"{company_code} 近{months}个月交易量趋势", fontsize=12)
        ax2.set_ylabel("交易笔数")
        for i, v in enumerate(transaction_counts):
            ax2.text(i, v + 5, str(v), ha="center")

        plt.tight_layout()
        chart_path = str(self.report_dir / f"trend_{company_code}_{end_date.strftime('%Y%m%d')}.png")
        plt.savefig(chart_path, dpi=100, bbox_inches="tight")
        plt.close()

        return chart_path

    def export_to_pdf(self, report: MonthlyReport, chart_path: Optional[str] = None,
                      output_path: Optional[str] = None) -> str:
        if not output_path:
            output_path = str(self.report_dir / f"{report.report_no}.pdf")

        company = config.get_company_by_code(report.company_code)
        company_name = company["name"] if company else report.company_code

        doc = SimpleDocTemplate(output_path, pagesize=A4)
        styles = getSampleStyleSheet()
        elements = []

        title_style = ParagraphStyle(
            "CustomTitle",
            parent=styles["Title"],
            fontSize=18,
            spaceAfter=20,
            textColor=colors.HexColor("#2E86AB")
        )
        elements.append(Paragraph(f"关联交易对账月度报告", title_style))
        elements.append(Paragraph(f"{company_name} ({report.company_code})", styles["Heading2"]))
        elements.append(Paragraph(f"报告期间: {report.report_year}年{report.report_month}月", styles["Normal"]))
        elements.append(Spacer(1, 0.5 * cm))

        summary_data = [
            ["指标", "数值"],
            ["总交易笔数", str(report.total_transactions)],
            ["总交易金额", f"{float(report.total_amount):,.2f}"],
            ["已匹配笔数", str(report.matched_count)],
            ["未匹配笔数", str(report.unmatched_count)],
            ["平均差异率", f"{float(report.avg_difference_rate):.2%}" if report.avg_difference_rate else "N/A"],
            ["最大差异率", f"{float(report.max_difference_rate):.2%}" if report.max_difference_rate else "N/A"],
            ["对账工单数", str(report.ticket_count)],
            ["已解决工单数", str(report.ticket_resolved_count)],
            ["价格调整次数", str(report.adjustment_count)],
            ["调整总金额", f"{float(report.adjustment_total_amount):,.2f}"],
            ["转让定价预警数", str(report.transfer_pricing_warnings)],
        ]

        table = Table(summary_data, colWidths=[8 * cm, 6 * cm])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2E86AB")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 12),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 12),
            ("BACKGROUND", (0, 1), (-1, -1), colors.whitesmoke),
            ("GRID", (0, 0), (-1, -1), 1, colors.gray),
            ("FONTSIZE", (0, 1), (-1, -1), 10),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.lightgrey])
        ]))
        elements.append(table)
        elements.append(Spacer(1, 1 * cm))

        if chart_path and os.path.exists(chart_path):
            elements.append(Paragraph("趋势分析", styles["Heading2"]))
            img = Image(chart_path, width=16 * cm, height=10 * cm)
            elements.append(img)

        elements.append(Spacer(1, 1 * cm))
        elements.append(Paragraph(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", styles["Normal"]))

        doc.build(elements)
        logger.info(f"PDF报表已导出: {output_path}")
        return output_path

    def get_monthly_reports(self, company_code: Optional[str] = None,
                            start_year: Optional[int] = None,
                            start_month: Optional[int] = None,
                            end_year: Optional[int] = None,
                            end_month: Optional[int] = None) -> List[MonthlyReport]:
        query = self.db.query(MonthlyReport)

        if company_code:
            query = query.filter(MonthlyReport.company_code == company_code)

        if start_year and start_month:
            query = query.filter(
                (MonthlyReport.report_year > start_year) |
                ((MonthlyReport.report_year == start_year) & (MonthlyReport.report_month >= start_month))
            )

        if end_year and end_month:
            query = query.filter(
                (MonthlyReport.report_year < end_year) |
                ((MonthlyReport.report_year == end_year) & (MonthlyReport.report_month <= end_month))
            )

        return query.order_by(MonthlyReport.report_year.desc(), MonthlyReport.report_month.desc()).all()
