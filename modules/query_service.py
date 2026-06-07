from datetime import datetime
from typing import List, Dict, Optional
from pathlib import Path
import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, func
from core.logger import logger, log_operation
from models import Transaction, ReconciliationMatch, ReconciliationTicket


class QueryService:
    def __init__(self, db: Session):
        self.db = db
        self.export_dir = Path(__file__).parent.parent / "exports"
        self.export_dir.mkdir(exist_ok=True)

    def query_transactions(self,
                           start_date: Optional[datetime] = None,
                           end_date: Optional[datetime] = None,
                           source_company: Optional[str] = None,
                           target_company: Optional[str] = None,
                           transaction_type: Optional[str] = None,
                           status: Optional[str] = None,
                           min_amount: Optional[float] = None,
                           max_amount: Optional[float] = None,
                           currency: Optional[str] = None) -> List[Transaction]:
        query = self.db.query(Transaction)

        if start_date:
            query = query.filter(Transaction.transaction_date >= start_date)
        if end_date:
            query = query.filter(Transaction.transaction_date < end_date)
        if source_company:
            query = query.filter(Transaction.source_company_code == source_company)
        if target_company:
            query = query.filter(Transaction.target_company_code == target_company)
        if transaction_type:
            query = query.filter(Transaction.transaction_type == transaction_type)
        if status:
            query = query.filter(Transaction.status == status)
        if min_amount:
            query = query.filter(Transaction.amount >= min_amount)
        if max_amount:
            query = query.filter(Transaction.amount <= max_amount)
        if currency:
            query = query.filter(Transaction.currency == currency)

        return query.order_by(Transaction.transaction_date.desc()).all()

    def query_reconciliation_records(self,
                                     start_date: Optional[datetime] = None,
                                     end_date: Optional[datetime] = None,
                                     source_company: Optional[str] = None,
                                     target_company: Optional[str] = None,
                                     match_status: Optional[str] = None,
                                     min_diff_rate: Optional[float] = None) -> List[ReconciliationMatch]:
        query = self.db.query(ReconciliationMatch)

        if start_date:
            query = query.filter(ReconciliationMatch.match_date >= start_date)
        if end_date:
            query = query.filter(ReconciliationMatch.match_date < end_date)
        if source_company:
            query = query.filter(ReconciliationMatch.source_company_code == source_company)
        if target_company:
            query = query.filter(ReconciliationMatch.target_company_code == target_company)
        if match_status:
            query = query.filter(ReconciliationMatch.match_status == match_status)
        if min_diff_rate:
            query = query.filter(ReconciliationMatch.difference_rate >= min_diff_rate)

        return query.order_by(ReconciliationMatch.match_date.desc()).all()

    def query_tickets(self,
                      start_date: Optional[datetime] = None,
                      end_date: Optional[datetime] = None,
                      source_company: Optional[str] = None,
                      target_company: Optional[str] = None,
                      status: Optional[str] = None,
                      escalated: Optional[bool] = None) -> List[ReconciliationTicket]:
        query = self.db.query(ReconciliationTicket)

        if start_date:
            query = query.filter(ReconciliationTicket.created_at >= start_date)
        if end_date:
            query = query.filter(ReconciliationTicket.created_at < end_date)
        if source_company:
            query = query.filter(ReconciliationTicket.source_company_code == source_company)
        if target_company:
            query = query.filter(ReconciliationTicket.target_company_code == target_company)
        if status:
            query = query.filter(ReconciliationTicket.status == status)
        if escalated is not None:
            query = query.filter(ReconciliationTicket.escalated == (1 if escalated else 0))

        return query.order_by(ReconciliationTicket.created_at.desc()).all()

    def export_transactions(self, transactions: List[Transaction],
                            format: str = "xlsx",
                            operator: str = "system") -> str:
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        filename = f"transactions_{timestamp}.{format}"
        filepath = str(self.export_dir / filename)

        data = [{
            "交易编号": t.transaction_no,
            "来源公司": t.source_company_code,
            "目标公司": t.target_company_code,
            "交易类型": t.transaction_type,
            "交易日期": t.transaction_date.strftime("%Y-%m-%d %H:%M:%S"),
            "金额": float(t.amount),
            "币种": t.currency,
            "数量": float(t.quantity) if t.quantity else None,
            "单价": float(t.unit_price) if t.unit_price else None,
            "产品编码": t.product_code,
            "产品名称": t.product_name,
            "合同编号": t.contract_no,
            "发票编号": t.invoice_no,
            "状态": t.status,
            "创建时间": t.created_at.strftime("%Y-%m-%d %H:%M:%S")
        } for t in transactions]

        df = pd.DataFrame(data)

        if format == "xlsx":
            df.to_excel(filepath, index=False, engine="openpyxl")
        elif format == "csv":
            df.to_csv(filepath, index=False, encoding="utf-8-sig")

        log_operation(
            "export_transactions",
            operator,
            f"导出 {len(transactions)} 条交易记录，格式: {format}",
        )

        logger.info(f"交易记录已导出: {filepath}")
        return filepath

    def export_reconciliation(self, matches: List[ReconciliationMatch],
                              format: str = "xlsx",
                              operator: str = "system") -> str:
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        filename = f"reconciliation_{timestamp}.{format}"
        filepath = str(self.export_dir / filename)

        data = [{
            "匹配批次号": m.match_batch_no,
            "来源公司": m.source_company_code,
            "目标公司": m.target_company_code,
            "交易类型": m.transaction_type,
            "币种": m.currency,
            "来源方金额": float(m.source_amount),
            "目标方金额": float(m.target_amount),
            "差异金额": float(m.difference_amount),
            "差异率": f"{float(m.difference_rate):.4%}",
            "匹配状态": m.match_status,
            "匹配时间": m.match_date.strftime("%Y-%m-%d %H:%M:%S"),
            "备注": m.remark
        } for m in matches]

        df = pd.DataFrame(data)

        if format == "xlsx":
            df.to_excel(filepath, index=False, engine="openpyxl")
        elif format == "csv":
            df.to_csv(filepath, index=False, encoding="utf-8-sig")

        log_operation(
            "export_reconciliation",
            operator,
            f"导出 {len(matches)} 条对账记录，格式: {format}"
        )

        logger.info(f"对账记录已导出: {filepath}")
        return filepath

    def export_tickets(self, tickets: List[ReconciliationTicket],
                       format: str = "xlsx",
                       operator: str = "system") -> str:
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        filename = f"tickets_{timestamp}.{format}"
        filepath = str(self.export_dir / filename)

        data = [{
            "工单编号": t.ticket_no,
            "匹配批次号": t.match_batch_no,
            "来源公司": t.source_company_code,
            "目标公司": t.target_company_code,
            "交易类型": t.transaction_type,
            "币种": t.currency,
            "来源方总额": float(t.total_source_amount),
            "目标方总额": float(t.total_target_amount),
            "总差异": float(t.total_difference),
            "差异率": f"{float(t.difference_rate):.4%}",
            "状态": t.status,
            "指派人(来源)": t.assigned_to_source,
            "指派人(目标)": t.assigned_to_target,
            "截止时间": t.deadline.strftime("%Y-%m-%d %H:%M:%S"),
            "是否升级": "是" if t.escalated else "否",
            "升级至": t.escalated_to,
            "升级时间": t.escalated_at.strftime("%Y-%m-%d %H:%M:%S") if t.escalated_at else None,
            "创建时间": t.created_at.strftime("%Y-%m-%d %H:%M:%S")
        } for t in tickets]

        df = pd.DataFrame(data)

        if format == "xlsx":
            df.to_excel(filepath, index=False, engine="openpyxl")
        elif format == "csv":
            df.to_csv(filepath, index=False, encoding="utf-8-sig")

        log_operation(
            "export_tickets",
            operator,
            f"导出 {len(tickets)} 条工单记录，格式: {format}"
        )

        logger.info(f"工单记录已导出: {filepath}")
        return filepath

    def query_and_export(self,
                         data_type: str,
                         start_date: Optional[datetime] = None,
                         end_date: Optional[datetime] = None,
                         source_company: Optional[str] = None,
                         target_company: Optional[str] = None,
                         transaction_type: Optional[str] = None,
                         status: Optional[str] = None,
                         format: str = "xlsx",
                         operator: str = "system") -> str:
        if data_type == "transactions":
            records = self.query_transactions(
                start_date, end_date, source_company, target_company,
                transaction_type, status
            )
            return self.export_transactions(records, format, operator)

        elif data_type == "reconciliation":
            records = self.query_reconciliation_records(
                start_date, end_date, source_company, target_company, status
            )
            return self.export_reconciliation(records, format, operator)

        elif data_type == "tickets":
            records = self.query_tickets(
                start_date, end_date, source_company, target_company, status
            )
            return self.export_tickets(records, format, operator)

        else:
            raise ValueError(f"不支持的数据类型: {data_type}")

    def get_statistics(self, start_date: Optional[datetime] = None,
                       end_date: Optional[datetime] = None,
                       company_code: Optional[str] = None) -> Dict:
        stats = {}

        trans_query = self.db.query(Transaction)
        if start_date:
            trans_query = trans_query.filter(Transaction.transaction_date >= start_date)
        if end_date:
            trans_query = trans_query.filter(Transaction.transaction_date < end_date)
        if company_code:
            trans_query = trans_query.filter(
                (Transaction.source_company_code == company_code) |
                (Transaction.target_company_code == company_code)
            )

        total_trans = trans_query.count()
        total_amount_row = trans_query.with_entities(func.sum(Transaction.amount)).first()
        total_amount = float(total_amount_row[0] or 0) if total_amount_row else 0

        by_type = {}
        type_results = trans_query.with_entities(
            Transaction.transaction_type,
            func.count(Transaction.id),
            func.sum(Transaction.amount)
        ).group_by(Transaction.transaction_type).all()

        for t_type, count, amount in type_results:
            by_type[t_type] = {"count": count, "amount": float(amount or 0)}

        stats["total_transactions"] = total_trans
        stats["by_type"] = by_type

        return stats
