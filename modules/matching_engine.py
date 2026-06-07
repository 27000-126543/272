import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Dict, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from core.config import config
from core.logger import logger, log_operation
from models import Transaction, ReconciliationMatch, ReconciliationTicket


class MatchingEngine:
    def __init__(self, db: Session):
        self.db = db
        self.diff_rate_threshold = Decimal(str(config.reconciliation["difference_rate_threshold"]))
        self.diff_amount_threshold = Decimal(str(config.reconciliation["difference_amount_threshold"]))

    def match_transactions(self, match_date: datetime = None) -> Tuple[List[Dict], str]:
        if match_date is None:
            match_date = datetime.now()

        batch_no = f"MATCH-{match_date.strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
        logger.info(f"开始交易匹配，批次号: {batch_no}")

        start_date = match_date - timedelta(days=1)
        end_date = match_date

        pending_transactions = self.db.query(Transaction).filter(
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date < end_date,
            Transaction.status == "pending"
        ).all()

        logger.info(f"待匹配交易数量: {len(pending_transactions)}")

        transaction_groups = self._group_transactions(pending_transactions)
        matches = []
        tickets_to_create = []

        for group_key, group in transaction_groups.items():
            group_matches, tickets = self._match_group(group_key, group, batch_no)
            matches.extend(group_matches)
            tickets_to_create.extend(tickets)

        self._save_matches(matches)
        self._save_tickets(tickets_to_create)
        self._update_transaction_status(matches)

        logger.info(f"匹配完成，生成 {len(matches)} 条匹配记录，{len(tickets_to_create)} 个对账工单")

        return matches, batch_no

    def _group_transactions(self, transactions: List[Transaction]) -> Dict:
        groups = {}
        for trans in transactions:
            key = (
                trans.source_company_code,
                trans.target_company_code,
                trans.transaction_type,
                trans.currency,
                trans.transaction_date.date()
            )
            if key not in groups:
                groups[key] = []
            groups[key].append(trans)
        return groups

    def _match_group(self, group_key: Tuple, transactions: List[Transaction],
                    batch_no: str) -> Tuple[List[Dict], List[Dict]]:
        source_co, target_co, trans_type, currency, trans_date = group_key

        source_trans = [t for t in transactions if t.source_company_code == source_co]
        target_trans = [t for t in transactions if t.source_company_code == target_co]

        source_total = sum((t.amount for t in source_trans), Decimal("0"))
        target_total = sum((t.amount for t in target_trans), Decimal("0"))

        matches = []
        tickets = []

        for s_trans in source_trans:
            for t_trans in target_trans:
                if self._can_match(s_trans, t_trans):
                    match_result = self._create_match(s_trans, t_trans, batch_no)
                    matches.append(match_result)

        if matches:
            total_source = sum((m["source_amount"] for m in matches), Decimal("0"))
            total_target = sum((m["target_amount"] for m in matches), Decimal("0"))
            diff_amount = abs(total_source - total_target)
            diff_rate = self._calculate_difference_rate(total_source, total_target)

            if self._needs_ticket(diff_amount, diff_rate):
                ticket = self._create_ticket(
                    source_co, target_co, trans_type, currency,
                    total_source, total_target, diff_amount, diff_rate,
                    batch_no, trans_date
                )
                tickets.append(ticket)
        else:
                    for match in matches:
                        match["match_status"] = "auto_confirmed"

        return matches, tickets

    def _can_match(self, trans1: Transaction, trans2: Transaction) -> bool:
        if trans1.product_code != trans2.product_code:
            return False

        date_diff = abs((trans1.transaction_date - trans2.transaction_date).days)
        if date_diff > 3:
            return False

        amount_ratio = min(trans1.amount / trans2.amount, trans2.amount / trans1.amount) if trans2.amount > 0 and trans1.amount > 0 else 0
        if amount_ratio < 0.8 or amount_ratio > 1.2:
            return False

        return True

    def _create_match(self, source_trans: Transaction, target_trans: Transaction,
                      batch_no: str) -> Dict:
        diff_amount = abs(source_trans.amount - target_trans.amount)
        avg_amount = (source_trans.amount + target_trans.amount) / 2
        diff_rate = (diff_amount / avg_amount) if avg_amount > 0 else Decimal("0")

        return {
            "match_batch_no": batch_no,
            "source_transaction_id": source_trans.id,
            "target_transaction_id": target_trans.id,
            "source_company_code": source_trans.source_company_code,
            "target_company_code": source_trans.target_company_code,
            "transaction_type": source_trans.transaction_type,
            "currency": source_trans.currency,
            "source_amount": source_trans.amount,
            "target_amount": target_trans.amount,
            "difference_amount": diff_amount,
            "difference_rate": diff_rate,
            "match_status": "matched",
            "match_date": datetime.now(),
            "remark": ""
        }

    def _calculate_difference_rate(self, amount1: Decimal, amount2: Decimal) -> Decimal:
        avg = (amount1 + amount2) / 2
        if avg == 0:
            return Decimal("0")
        return abs(amount1 - amount2) / avg

    def _needs_ticket(self, diff_amount: Decimal, diff_rate: Decimal) -> bool:
        return diff_rate > self.diff_rate_threshold or diff_amount > self.diff_amount_threshold

    def _create_ticket(self, source_co: str, target_co: str, trans_type: str,
                        currency: str, total_source: Decimal, total_target: Decimal,
                        diff_amount: Decimal, diff_rate: Decimal, batch_no: str,
                        trans_date: datetime.date) -> Dict:
        ticket_no = f"TKT-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        timeout_hours = config.reconciliation["confirmation_timeout_hours"]
        deadline = datetime.now() + timedelta(hours=timeout_hours)

        return {
            "ticket_no": ticket_no,
            "match_batch_no": batch_no,
            "source_company_code": source_co,
            "target_company_code": target_co,
            "transaction_type": trans_type,
            "currency": currency,
            "total_source_amount": total_source,
            "total_target_amount": total_target,
            "total_difference": diff_amount,
            "difference_rate": diff_rate,
            "status": "pending",
            "assigned_to_source": f"{source_co}_财务",
            "assigned_to_target": f"{target_co}_财务",
            "deadline": deadline,
            "escalated": 0,
            "created_at": datetime.now(),
            "updated_at": datetime.now()
        }

    def _save_matches(self, matches: List[Dict]):
        if not matches:
            return

        batch_size = config.system["batch_size"]
        for i in range(0, len(matches), batch_size):
            batch = matches[i:i + batch_size]
            match_objects = [ReconciliationMatch(**m) for m in batch]
            self.db.bulk_save_objects(match_objects)
            self.db.commit()

        log_operation("bulk_match", "system", f"批量保存 {len(matches)} 条匹配记录")

    def _save_tickets(self, tickets: List[Dict]):
        if not tickets:
            return

        ticket_objects = [ReconciliationTicket(**t) for t in tickets]
        self.db.bulk_save_objects(ticket_objects)
        self.db.commit()

        for ticket in tickets:
            log_operation(
                "create_ticket",
                "system",
                f"创建对账工单 {ticket['ticket_no']}，差异率 {float(ticket['difference_rate']):.2%}",
                company_code=ticket["source_company_code"]
            )

    def _update_transaction_status(self, matches: List[Dict]):
        trans_ids = set()
        for match in matches:
            trans_ids.add(match["source_transaction_id"])
            trans_ids.add(match["target_transaction_id"])

        if trans_ids:
            self.db.query(Transaction).filter(
                Transaction.id.in_(trans_ids)
            ).update({"status": "matched"}, synchronize_session=False)
            self.db.commit()
