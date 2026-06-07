import uuid
import json
from datetime import datetime
from decimal import Decimal
from typing import List, Dict, Optional
import pandas as pd
from sqlalchemy.orm import Session
from core.logger import logger, log_operation, log_alert
from models import ExceptionTransaction, ElectronicVoucher


class ExceptionTransactionManager:
    def __init__(self, db: Session):
        self.db = db

    def import_exception_transactions(self, file_path: str, created_by: str) -> Dict:
        try:
            if file_path.endswith(".xlsx") or file_path.endswith(".xls"):
                df = pd.read_excel(file_path)
            elif file_path.endswith(".csv"):
                df = pd.read_csv(file_path)
            else:
                return {"success": False, "message": "不支持的文件格式"}

            records = df.to_dict("records")
            results = {
                "total": len(records),
                "success": 0,
                "failed": 0,
                "errors": []
            }

            for idx, record in enumerate(records):
                try:
                    self._create_exception_transaction(record, created_by)
                    results["success"] += 1
                except Exception as e:
                    results["failed"] += 1
                    results["errors"].append(f"第{idx+2}行: {str(e)}")

            logger.info(f"导入例外交易完成，成功: {results['success']}, 失败: {results['failed']}")
            return results

        except Exception as e:
            logger.error(f"导入例外交易文件失败: {str(e)}")
            return {"success": False, "message": f"文件读取失败: {str(e)}"}

    def _create_exception_transaction(self, data: Dict, created_by: str) -> ExceptionTransaction:
        exception_no = f"EXC-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        voucher_no = f"VOU-EXC-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

        amount = Decimal(str(data.get("amount", 0)))

        transaction = ExceptionTransaction(
            exception_no=exception_no,
            source_company_code=data.get("source_company_code"),
            target_company_code=data.get("target_company_code"),
            transaction_type=data.get("transaction_type", "interest"),
            transaction_date=pd.to_datetime(data.get("transaction_date")).to_pydatetime(),
            amount=amount,
            currency=data.get("currency", "CNY"),
            description=data.get("description", ""),
            contract_no=data.get("contract_no"),
            interest_rate=Decimal(str(data.get("interest_rate", 0))) if data.get("interest_rate") else None,
            created_by=created_by,
            created_at=datetime.now()
        )

        is_compliant, compliance_remark = self._validate_compliance(transaction)
        transaction.is_compliant = 1 if is_compliant else 0
        transaction.compliance_remark = compliance_remark
        transaction.voucher_no = voucher_no

        self.db.add(transaction)
        self.db.flush()

        if is_compliant:
            self._generate_voucher(transaction)

        self.db.commit()

        log_operation(
            "create_exception_transaction",
            created_by,
            f"创建例外交易 {exception_no}，合规性: {'合规' if is_compliant else '不合规'}",
            company_code=transaction.source_company_code
        )

        if not is_compliant:
            log_alert(
                "exception_transaction_non_compliant",
                f"例外交易 {exception_no} 合规校验不通过: {compliance_remark}",
                severity="warning",
                metadata={"exception_no": exception_no}
            )

        return transaction

    def create_manual_exception(self, data: Dict, created_by: str) -> ExceptionTransaction:
        return self._create_exception_transaction(data, created_by)

    def _validate_compliance(self, transaction: ExceptionTransaction) -> tuple:
        if transaction.transaction_type == "interest":
            return self._validate_interest_transaction(transaction)
        elif transaction.transaction_type == "service_fee":
            return self._validate_service_fee_transaction(transaction)
        elif transaction.transaction_type == "royalty":
            return self._validate_royalty_transaction(transaction)
        else:
            return True, ""

    def _validate_interest_transaction(self, transaction: ExceptionTransaction) -> tuple:
        if not transaction.interest_rate:
            return False, "缺少利率信息"

        rate = float(transaction.interest_rate)
        if rate < 0.03 or rate > 0.15:
            return False, f"利率 {rate:.2%} 超出合理区间 (3%-15%)"

        if not transaction.contract_no:
            return False, "缺少合同编号"

        return True, "符合关联方借贷利息相关规定"

    def _validate_service_fee_transaction(self, transaction: ExceptionTransaction) -> tuple:
        if not transaction.description or len(transaction.description) < 10:
            return False, "服务费用说明不完整"

        if not transaction.contract_no:
            return False, "缺少服务合同编号"

        return True, "符合关联方服务费用相关规定"

    def _validate_royalty_transaction(self, transaction: ExceptionTransaction) -> tuple:
        if not transaction.description:
            return False, "特许权使用费说明缺失"

        return True, "符合特许权使用费相关规定"

    def _generate_voucher(self, transaction: ExceptionTransaction):
        debit_account, credit_account = self._get_accounts(transaction.transaction_type)

        source_voucher = ElectronicVoucher(
            voucher_no=transaction.voucher_no + "-S",
            source_type="exception",
            source_id=transaction.id,
            company_code=transaction.source_company_code,
            counterparty_code=transaction.target_company_code,
            transaction_date=transaction.transaction_date,
            amount=transaction.amount,
            currency=transaction.currency,
            debit_account=debit_account,
            credit_account=credit_account,
            voucher_content=f"例外交易凭证: {transaction.description}",
            generated_by="system",
            generated_at=datetime.now()
        )
        self.db.add(source_voucher)

        target_voucher = ElectronicVoucher(
            voucher_no=transaction.voucher_no + "-T",
            source_type="exception",
            source_id=transaction.id,
            company_code=transaction.target_company_code,
            counterparty_code=transaction.source_company_code,
            transaction_date=transaction.transaction_date,
            amount=transaction.amount,
            currency=transaction.currency,
            debit_account=credit_account,
            credit_account=debit_account,
            voucher_content=f"例外交易凭证: {transaction.description}",
            generated_by="system",
            generated_at=datetime.now()
        )
        self.db.add(target_voucher)

    def _get_accounts(self, transaction_type: str) -> tuple:
        account_map = {
            "interest": ("财务费用-利息支出", "应付利息-关联方"),
            "service_fee": ("管理费用-服务费", "其他应付款-关联方"),
            "royalty": ("管理费用-特许权使用费", "其他应付款-关联方"),
            "guarantee_fee": ("财务费用-担保费", "其他应付款-关联方"),
        }
        return account_map.get(transaction_type, ("管理费用-其他", "其他应付款-关联方"))

    def get_exception_transactions(self, company_code: Optional[str] = None,
                                   is_compliant: Optional[bool] = None,
                                   start_date: Optional[datetime] = None,
                                   end_date: Optional[datetime] = None) -> List[ExceptionTransaction]:
        query = self.db.query(ExceptionTransaction)

        if company_code:
            query = query.filter(
                (ExceptionTransaction.source_company_code == company_code) |
                (ExceptionTransaction.target_company_code == company_code)
            )

        if is_compliant is not None:
            query = query.filter(ExceptionTransaction.is_compliant == (1 if is_compliant else 0))

        if start_date:
            query = query.filter(ExceptionTransaction.transaction_date >= start_date)
        if end_date:
            query = query.filter(ExceptionTransaction.transaction_date < end_date)

        return query.order_by(ExceptionTransaction.created_at.desc()).all()

    def approve_exception(self, exception_no: str, approved_by: str) -> bool:
        transaction = self.db.query(ExceptionTransaction).filter(
            ExceptionTransaction.exception_no == exception_no
        ).first()

        if not transaction:
            return False

        transaction.approved_by = approved_by
        transaction.approved_at = datetime.now()
        self.db.commit()

        log_operation(
            "approve_exception",
            approved_by,
            f"审批例外交易 {exception_no}",
            company_code=transaction.source_company_code
        )

        return True
