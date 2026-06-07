import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from core.config import config
from core.logger import logger, log_operation, log_alert
from models import ReconciliationTicket, ReconciliationMatch, ElectronicVoucher


class TicketManager:
    def __init__(self, db: Session):
        self.db = db

    def confirm_ticket(self, ticket_no: str, confirmer: str, company_code: str,
                       adjustment_amount: Optional[Decimal] = None,
                       adjustment_remark: Optional[str] = None) -> bool:
        ticket = self.db.query(ReconciliationTicket).filter(
            ReconciliationTicket.ticket_no == ticket_no
        ).first()

        if not ticket:
            logger.error(f"工单 {ticket_no} 不存在")
            return False

        if ticket.status == "confirmed":
            logger.warning(f"工单 {ticket_no} 已确认，无需重复操作")
            return True

        is_source = (company_code == ticket.source_company_code)
        is_target = (company_code == ticket.target_company_code)

        if not is_source and not is_target:
            logger.error(f"用户 {confirmer} 无权确认工单 {ticket_no}")
            return False

        if is_source:
            ticket.confirmed_by_source = confirmer
        if is_target:
            ticket.confirmed_by_target = confirmer

        if adjustment_amount is not None:
            ticket.adjustment_amount = adjustment_amount
        if adjustment_remark:
            ticket.adjustment_remark = adjustment_remark

        if ticket.confirmed_by_source and ticket.confirmed_by_target:
            ticket.status = "confirmed"
            ticket.confirmed_at = datetime.now()
            self._after_ticket_confirmed(ticket)
            logger.info(f"工单 {ticket_no} 已由双方确认完成")
        else:
            logger.info(f"工单 {ticket_no} 已由 {confirmer} 确认，等待另一方确认")

        ticket.updated_at = datetime.now()
        self.db.commit()

        log_operation(
            "confirm_ticket",
            confirmer,
            f"确认工单 {ticket_no}",
            company_code=company_code,
            transaction_id=ticket.id
        )

        return True

    def _after_ticket_confirmed(self, ticket: ReconciliationTicket):
        matches = self.db.query(ReconciliationMatch).filter(
            ReconciliationMatch.match_batch_no == ticket.match_batch_no
        ).all()

        for match in matches:
            match.match_status = "confirmed"

        self._generate_vouchers(ticket, matches)

    def _generate_vouchers(self, ticket: ReconciliationTicket, matches: List[ReconciliationMatch]):
        for match in matches:
            voucher_no = f"VOU-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

            source_voucher = ElectronicVoucher(
                voucher_no=voucher_no + "-S",
                source_type="reconciliation",
                source_id=match.id,
                company_code=match.source_company_code,
                counterparty_code=match.target_company_code,
                transaction_date=match.match_date,
                amount=match.source_amount,
                currency=match.currency,
                debit_account="应收账款-内部关联方",
                credit_account="主营业务收入",
                voucher_content=f"内部交易对账确认，批次号: {ticket.match_batch_no}",
                generated_by="system",
                generated_at=datetime.now()
            )
            self.db.add(source_voucher)

            target_voucher = ElectronicVoucher(
                voucher_no=voucher_no + "-T",
                source_type="reconciliation",
                source_id=match.id,
                company_code=match.target_company_code,
                counterparty_code=match.source_company_code,
                transaction_date=match.match_date,
                amount=match.target_amount,
                currency=match.currency,
                debit_account="库存商品/原材料",
                credit_account="应付账款-内部关联方",
                voucher_content=f"内部交易对账确认，批次号: {ticket.match_batch_no}",
                generated_by="system",
                generated_at=datetime.now()
            )
            self.db.add(target_voucher)

        self.db.commit()
        logger.info(f"工单 {ticket.ticket_no} 已生成电子凭证")

    def check_and_escalate_overdue(self) -> int:
        now = datetime.now()
        escalation_role = config.reconciliation["escalation_role"]

        overdue_tickets = self.db.query(ReconciliationTicket).filter(
            and_(
                ReconciliationTicket.status == "pending",
                ReconciliationTicket.deadline < now,
                ReconciliationTicket.escalated == 0
            )
        ).all()

        escalated_count = 0
        for ticket in overdue_tickets:
            ticket.escalated = 1
            ticket.escalated_to = escalation_role
            ticket.escalated_at = now
            ticket.updated_at = now
            escalated_count += 1

            log_alert(
                "ticket_overdue",
                f"对账工单 {ticket.ticket_no} 已超时，已升级至 {escalation_role}",
                severity="high",
                metadata={
                    "ticket_no": ticket.ticket_no,
                    "source_company": ticket.source_company_code,
                    "target_company": ticket.target_company_code,
                    "deadline": ticket.deadline.isoformat()
                }
            )

        if escalated_count > 0:
            self.db.commit()
            logger.info(f"已升级 {escalated_count} 个超期工单")

        return escalated_count

    def get_tickets_by_status(self, status: str, company_code: Optional[str] = None) -> List[ReconciliationTicket]:
        query = self.db.query(ReconciliationTicket).filter(ReconciliationTicket.status == status)

        if company_code:
            query = query.filter(
                or_(
                    ReconciliationTicket.source_company_code == company_code,
                    ReconciliationTicket.target_company_code == company_code
                )
            )

        return query.order_by(ReconciliationTicket.created_at.desc()).all()

    def get_ticket_detail(self, ticket_no: str) -> Optional[dict]:
        ticket = self.db.query(ReconciliationTicket).filter(
            ReconciliationTicket.ticket_no == ticket_no
        ).first()

        if not ticket:
            return None

        matches = self.db.query(ReconciliationMatch).filter(
            ReconciliationMatch.match_batch_no == ticket.match_batch_no
        ).all()

        return {
            "ticket": ticket,
            "matches": matches
        }
