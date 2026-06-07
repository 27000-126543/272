from sqlalchemy import Column, String, Integer, DateTime, Numeric, Text, Boolean, ForeignKey, Index, SmallInteger
from sqlalchemy.orm import relationship
from datetime import datetime
from core.database import Base

MySQLBigInt = Integer
MySQLDecimal = Numeric
MySQLTinyInt = SmallInteger


class Company(Base):
    __tablename__ = "companies"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    erp_api = Column(String(256))
    financial_contact = Column(String(64))
    financial_email = Column(String(128))
    is_active = Column(MySQLTinyInt, default=1)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    __table_args__ = (
        Index("idx_company_code", "code", unique=True),
    )


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    transaction_no = Column(String(64), unique=True, nullable=False, index=True)
    source_company_code = Column(String(32), nullable=False, index=True)
    target_company_code = Column(String(32), nullable=False, index=True)
    transaction_type = Column(String(32), nullable=False, index=True)
    transaction_date = Column(DateTime, nullable=False, index=True)
    amount = Column(MySQLDecimal(18, 2), nullable=False)
    currency = Column(String(16), nullable=False, default="CNY")
    quantity = Column(MySQLDecimal(18, 4))
    unit_price = Column(MySQLDecimal(18, 6))
    product_code = Column(String(64))
    product_name = Column(String(256))
    contract_no = Column(String(64))
    invoice_no = Column(String(64))
    remark = Column(Text)
    data_source = Column(String(32))
    source_system = Column(String(32))
    status = Column(String(32), default="pending")
    created_at = Column(DateTime, default=datetime.now, index=True)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    __table_args__ = (
        Index("idx_source_target", "source_company_code", "target_company_code"),
        Index("idx_type_date", "transaction_type", "transaction_date"),
        Index("idx_status_created", "status", "created_at"),
    )


class ReconciliationMatch(Base):
    __tablename__ = "reconciliation_matches"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    match_batch_no = Column(String(64), nullable=False, index=True)
    source_transaction_id = Column(MySQLBigInt, ForeignKey("transactions.id"), nullable=False)
    target_transaction_id = Column(MySQLBigInt, ForeignKey("transactions.id"), nullable=False)
    source_company_code = Column(String(32), nullable=False, index=True)
    target_company_code = Column(String(32), nullable=False, index=True)
    transaction_type = Column(String(32), nullable=False)
    currency = Column(String(16), nullable=False)
    source_amount = Column(MySQLDecimal(18, 2), nullable=False)
    target_amount = Column(MySQLDecimal(18, 2), nullable=False)
    difference_amount = Column(MySQLDecimal(18, 2), nullable=False)
    difference_rate = Column(MySQLDecimal(10, 6), nullable=False)
    match_status = Column(String(32), default="matched", index=True)
    match_date = Column(DateTime, default=datetime.now)
    remark = Column(String(512))

    __table_args__ = (
        Index("idx_batch_no", "match_batch_no"),
        Index("idx_companies_status", "source_company_code", "target_company_code", "match_status"),
        Index("idx_match_date", "match_date"),
    )


class ReconciliationTicket(Base):
    __tablename__ = "reconciliation_tickets"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    ticket_no = Column(String(64), unique=True, nullable=False, index=True)
    match_batch_no = Column(String(64), nullable=False, index=True)
    source_company_code = Column(String(32), nullable=False, index=True)
    target_company_code = Column(String(32), nullable=False, index=True)
    transaction_type = Column(String(32), nullable=False)
    currency = Column(String(16), nullable=False)
    total_source_amount = Column(MySQLDecimal(18, 2), nullable=False)
    total_target_amount = Column(MySQLDecimal(18, 2), nullable=False)
    total_difference = Column(MySQLDecimal(18, 2), nullable=False)
    difference_rate = Column(MySQLDecimal(10, 6), nullable=False)
    status = Column(String(32), default="pending", index=True)
    assigned_to_source = Column(String(64))
    assigned_to_target = Column(String(64))
    deadline = Column(DateTime, nullable=False)
    escalated = Column(MySQLTinyInt, default=0)
    escalated_to = Column(String(64))
    escalated_at = Column(DateTime)
    confirmed_by_source = Column(String(64))
    confirmed_by_target = Column(String(64))
    confirmed_at = Column(DateTime)
    adjustment_amount = Column(MySQLDecimal(18, 2))
    adjustment_remark = Column(Text)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    __table_args__ = (
        Index("idx_status_deadline", "status", "deadline"),
        Index("idx_companies_created", "source_company_code", "target_company_code", "created_at"),
    )


class TransferPricingCheck(Base):
    __tablename__ = "transfer_pricing_checks"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    check_no = Column(String(64), unique=True, nullable=False, index=True)
    transaction_id = Column(MySQLBigInt, ForeignKey("transactions.id"), nullable=False)
    source_company_code = Column(String(32), nullable=False, index=True)
    target_company_code = Column(String(32), nullable=False, index=True)
    product_code = Column(String(64))
    unit_price = Column(MySQLDecimal(18, 6), nullable=False)
    benchmark_price_low = Column(MySQLDecimal(18, 6), nullable=False)
    benchmark_price_high = Column(MySQLDecimal(18, 6), nullable=False)
    benchmark_price_avg = Column(MySQLDecimal(18, 6))
    deviation_rate = Column(MySQLDecimal(10, 6), nullable=False)
    is_fair = Column(MySQLTinyInt, default=1)
    check_method = Column(String(64))
    suggestion = Column(Text)
    checked_at = Column(DateTime, default=datetime.now)

    __table_args__ = (
        Index("idx_company_product", "source_company_code", "product_code"),
        Index("idx_is_fair", "is_fair"),
    )


class ExceptionTransaction(Base):
    __tablename__ = "exception_transactions"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    exception_no = Column(String(64), unique=True, nullable=False, index=True)
    source_company_code = Column(String(32), nullable=False, index=True)
    target_company_code = Column(String(32), nullable=False, index=True)
    transaction_type = Column(String(32), nullable=False)
    transaction_date = Column(DateTime, nullable=False)
    amount = Column(MySQLDecimal(18, 2), nullable=False)
    currency = Column(String(16), nullable=False, default="CNY")
    description = Column(Text)
    contract_no = Column(String(64))
    interest_rate = Column(MySQLDecimal(10, 6))
    is_compliant = Column(MySQLTinyInt, default=1, index=True)
    compliance_remark = Column(Text)
    voucher_no = Column(String(64), unique=True)
    created_by = Column(String(64))
    created_at = Column(DateTime, default=datetime.now)
    approved_by = Column(String(64))
    approved_at = Column(DateTime)

    __table_args__ = (
        Index("idx_companies_date", "source_company_code", "target_company_code", "transaction_date"),
    )


class ElectronicVoucher(Base):
    __tablename__ = "electronic_vouchers"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    voucher_no = Column(String(64), unique=True, nullable=False, index=True)
    source_type = Column(String(32), nullable=False)
    source_id = Column(MySQLBigInt, nullable=False)
    company_code = Column(String(32), nullable=False, index=True)
    counterparty_code = Column(String(32), nullable=False)
    transaction_date = Column(DateTime, nullable=False)
    amount = Column(MySQLDecimal(18, 2), nullable=False)
    currency = Column(String(16), nullable=False)
    debit_account = Column(String(64))
    credit_account = Column(String(64))
    voucher_content = Column(Text)
    generated_by = Column(String(64))
    generated_at = Column(DateTime, default=datetime.now)

    __table_args__ = (
        Index("idx_company_date", "company_code", "transaction_date"),
    )


class MonthlyReport(Base):
    __tablename__ = "monthly_reports"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    report_no = Column(String(64), unique=True, nullable=False, index=True)
    company_code = Column(String(32), nullable=False, index=True)
    report_year = Column(Integer, nullable=False)
    report_month = Column(Integer, nullable=False)
    total_transactions = Column(Integer, default=0)
    total_amount = Column(MySQLDecimal(18, 2), default=0)
    matched_count = Column(Integer, default=0)
    unmatched_count = Column(Integer, default=0)
    avg_difference_rate = Column(MySQLDecimal(10, 6))
    max_difference_rate = Column(MySQLDecimal(10, 6))
    adjustment_count = Column(Integer, default=0)
    adjustment_total_amount = Column(MySQLDecimal(18, 2), default=0)
    transfer_pricing_warnings = Column(Integer, default=0)
    ticket_count = Column(Integer, default=0)
    ticket_resolved_count = Column(Integer, default=0)
    generated_at = Column(DateTime, default=datetime.now)

    __table_args__ = (
        Index("idx_company_period", "company_code", "report_year", "report_month", unique=True),
    )


class AuditTask(Base):
    __tablename__ = "audit_tasks"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    audit_no = Column(String(64), unique=True, nullable=False, index=True)
    company_code = Column(String(32), nullable=False, index=True)
    trigger_reason = Column(String(256))
    start_period = Column(String(16), nullable=False)
    end_period = Column(String(16), nullable=False)
    status = Column(String(32), default="pending", index=True)
    assigned_auditor = Column(String(64))
    checklist = Column(Text)
    findings = Column(Text)
    conclusion = Column(Text)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.now)

    __table_args__ = (
        Index("idx_company_status", "company_code", "status"),
    )


class OperationLog(Base):
    __tablename__ = "operation_logs"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    operation_type = Column(String(64), nullable=False, index=True)
    operator = Column(String(64), nullable=False)
    company_code = Column(String(32), index=True)
    transaction_id = Column(MySQLBigInt, index=True)
    ticket_id = Column(MySQLBigInt, index=True)
    details = Column(Text)
    ip_address = Column(String(64))
    created_at = Column(DateTime, default=datetime.now, index=True)

    __table_args__ = (
        Index("idx_type_created", "operation_type", "created_at"),
    )


class AlertNotification(Base):
    __tablename__ = "alert_notifications"

    id = Column(MySQLBigInt, primary_key=True, autoincrement=True)
    alert_type = Column(String(64), nullable=False, index=True)
    severity = Column(String(32), nullable=False)
    title = Column(String(256), nullable=False)
    message = Column(Text)
    channel = Column(String(32), default="wechat_work")
    recipient = Column(String(128))
    is_sent = Column(MySQLTinyInt, default=0)
    sent_at = Column(DateTime)
    metadata_json = Column(Text)
    created_at = Column(DateTime, default=datetime.now)

    __table_args__ = (
        Index("idx_type_sent", "alert_type", "is_sent", "created_at"),
    )
