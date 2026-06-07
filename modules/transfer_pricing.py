import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Dict, Optional
from sqlalchemy.orm import Session
from core.config import config
from core.logger import logger, log_operation, log_alert
from models import Transaction, TransferPricingCheck


class TransferPricingValidator:
    def __init__(self, db: Session):
        self.db = db
        self.reasonable_low = Decimal(str(config.transfer_pricing["reasonable_range_low"]))
        self.reasonable_high = Decimal(str(config.transfer_pricing["reasonable_range_high"]))
        self.benchmark_method = config.transfer_pricing["benchmark_method"]

    def validate_transaction(self, transaction: Transaction) -> TransferPricingCheck:
        benchmark_low, benchmark_high, benchmark_avg = self._get_benchmark_price(transaction)

        deviation_rate = self._calculate_deviation(transaction.unit_price, benchmark_avg)

        is_fair = 1 if (benchmark_low <= transaction.unit_price <= benchmark_high) else 0

        check_no = f"TP-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

        suggestion = ""
        if not is_fair:
            if transaction.unit_price < benchmark_low:
                suggestion = f"建议上调价格至 {float(benchmark_avg):.2f}-{float(benchmark_high):.2f} 区间"
            else:
                suggestion = f"建议下调价格至 {float(benchmark_low):.2f}-{float(benchmark_avg):.2f} 区间"

            log_alert(
                "transfer_pricing_unfair",
                f"交易 {transaction.transaction_no} 转让定价偏离合理区间，偏差率 {float(deviation_rate):.2%}",
                severity="warning",
                metadata={
                    "transaction_no": transaction.transaction_no,
                    "product_code": transaction.product_code,
                    "unit_price": float(transaction.unit_price),
                    "deviation_rate": float(deviation_rate)
                }
            )

        check = TransferPricingCheck(
            check_no=check_no,
            transaction_id=transaction.id,
            source_company_code=transaction.source_company_code,
            target_company_code=transaction.target_company_code,
            product_code=transaction.product_code,
            unit_price=transaction.unit_price,
            benchmark_price_low=benchmark_low,
            benchmark_price_high=benchmark_high,
            benchmark_price_avg=benchmark_avg,
            deviation_rate=deviation_rate,
            is_fair=is_fair,
            check_method=self.benchmark_method,
            suggestion=suggestion,
            checked_at=datetime.now()
        )

        self.db.add(check)
        self.db.commit()

        log_operation(
            "transfer_pricing_check",
            "system",
            f"校验交易 {transaction.transaction_no} 转让定价，结果: {'公允' if is_fair else '不公允'}",
            company_code=transaction.source_company_code,
            transaction_id=transaction.id
        )

        return check

    def validate_batch(self, transactions: List[Transaction]) -> List[TransferPricingCheck]:
        results = []
        warning_count = 0

        for transaction in transactions:
            if transaction.transaction_type in ["purchase", "sale"] and transaction.unit_price and transaction.product_code:
                check = self.validate_transaction(transaction)
                results.append(check)
                if not check.is_fair:
                    warning_count += 1

        logger.info(f"批量转让定价校验完成，共校验 {len(results)} 笔交易，{warning_count} 笔存在定价异常")
        return results

    def validate_by_date_range(self, start_date: datetime, end_date: datetime) -> List[TransferPricingCheck]:
        transactions = self.db.query(Transaction).filter(
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date < end_date,
            Transaction.status == "matched"
        ).all()

        logger.info(f"开始校验 {start_date.date()} 至 {end_date.date()} 的 {len(transactions)} 笔交易转让定价")
        return self.validate_batch(transactions)

    def _get_benchmark_price(self, transaction: Transaction) -> tuple:
        similar_transactions = self.db.query(Transaction).filter(
            Transaction.product_code == transaction.product_code,
            Transaction.transaction_type.in_(["purchase", "sale"]),
            Transaction.transaction_date >= datetime.now().replace(day=1) - (datetime.now() - datetime(2000, 1, 1)).days * 0,
            Transaction.id != transaction.id
        ).limit(20).all()

        if similar_transactions and len(similar_transactions) >= 3:
            prices = [t.unit_price for t in similar_transactions if t.unit_price]
            prices.sort()
            n = len(prices)
            q1 = prices[n // 4]
            q3 = prices[(3 * n) // 4]
            avg_price = sum(prices) / n
            return q1 * self.reasonable_low, q3 * self.reasonable_high, avg_price
        else:
            base_price = self._get_base_price(transaction.product_code)
            return (
                base_price * self.reasonable_low,
                base_price * self.reasonable_high,
                base_price
            )

    def _get_base_price(self, product_code: str) -> Decimal:
        base_prices = {
            "P001": Decimal("150.00"),
            "P002": Decimal("280.50"),
            "P003": Decimal("520.00"),
            "P004": Decimal("85.30"),
            "P005": Decimal("1200.00"),
            "S001": Decimal("5000.00"),
            "S002": Decimal("8000.00"),
        }
        return base_prices.get(product_code, Decimal("100.00"))

    def _calculate_deviation(self, actual_price: Decimal, benchmark_price: Decimal) -> Decimal:
        if benchmark_price == 0:
            return Decimal("0")
        return abs(actual_price - benchmark_price) / benchmark_price

    def get_unfair_pricing_summary(self, company_code: Optional[str] = None,
                                   start_date: Optional[datetime] = None,
                                   end_date: Optional[datetime] = None) -> List[Dict]:
        query = self.db.query(TransferPricingCheck).filter(TransferPricingCheck.is_fair == 0)

        if company_code:
            query = query.filter(
                (TransferPricingCheck.source_company_code == company_code) |
                (TransferPricingCheck.target_company_code == company_code)
            )

        if start_date:
            query = query.filter(TransferPricingCheck.checked_at >= start_date)
        if end_date:
            query = query.filter(TransferPricingCheck.checked_at < end_date)

        checks = query.order_by(TransferPricingCheck.checked_at.desc()).all()
        return [
            {
                "check_no": c.check_no,
                "product_code": c.product_code,
                "unit_price": float(c.unit_price),
                "deviation_rate": float(c.deviation_rate),
                "suggestion": c.suggestion,
                "checked_at": c.checked_at
            }
            for c in checks
        ]
