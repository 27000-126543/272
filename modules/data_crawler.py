import random
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Dict
from faker import Faker
from core.logger import logger

fake = Faker("zh_CN")


class MockERPDataSource:
    def __init__(self, company_code: str, company_name: str):
        self.company_code = company_code
        self.company_name = company_name
        self.transaction_types = ["purchase", "sale", "expense_allocation"]
        self.currencies = ["CNY", "USD", "EUR"]
        self.products = [
            {"code": "P001", "name": "电子元件A", "base_price": 150.00},
            {"code": "P002", "name": "电子元件B", "base_price": 280.50},
            {"code": "P003", "name": "组装配件C", "base_price": 520.00},
            {"code": "P004", "name": "原材料D", "base_price": 85.30},
            {"code": "P005", "name": "半成品E", "base_price": 1200.00},
            {"code": "S001", "name": "技术服务", "base_price": 5000.00},
            {"code": "S002", "name": "咨询服务", "base_price": 8000.00},
            {"code": "S003", "name": "管理费用分摊", "base_price": 0},
        ]

    def generate_transactions(self, target_companies: List[Dict], start_date: datetime,
                              end_date: datetime, count_per_day: int = 50) -> List[Dict]:
        transactions = []
        current_date = start_date

        while current_date <= end_date:
            for _ in range(count_per_day):
                target = random.choice(target_companies)
                trans_type = random.choice(self.transaction_types)
                product = random.choice(self.products)
                currency = random.choice(self.currencies)
                quantity = random.randint(1, 500)

                if trans_type == "expense_allocation":
                    amount = round(random.uniform(5000, 200000), 2)
                    quantity = 1
                    unit_price = amount
                else:
                    price_variance = random.uniform(0.9, 1.1)
                    unit_price = round(product["base_price"] * price_variance, 6)
                    amount = round(quantity * unit_price, 2)

                transaction_date = current_date + timedelta(
                    hours=random.randint(8, 18),
                    minutes=random.randint(0, 59)
                )

                transaction = {
                    "transaction_no": f"{self.company_code}-{trans_type[:3].upper()}-{transaction_date.strftime('%Y%m%d')}-{random.randint(10000, 99999)}",
                    "source_company_code": self.company_code,
                    "target_company_code": target["code"],
                    "transaction_type": trans_type,
                    "transaction_date": transaction_date,
                    "amount": Decimal(str(amount)),
                    "currency": currency,
                    "quantity": Decimal(str(quantity)),
                    "unit_price": Decimal(str(unit_price)),
                    "product_code": product["code"],
                    "product_name": product["name"],
                    "contract_no": f"CT-{current_date.strftime('%Y%m')}-{random.randint(1000, 9999)}",
                    "invoice_no": f"INV-{transaction_date.strftime('%Y%m%d')}-{random.randint(10000, 99999)}",
                    "remark": fake.text(max_nb_chars=100),
                    "data_source": "erp",
                    "source_system": f"ERP-{self.company_code}"
                }
                transactions.append(transaction)

            current_date += timedelta(days=1)

        logger.info(f"公司 {self.company_name} 生成 {len(transactions)} 条模拟交易数据")
        return transactions


class ERPDataCrawler:
    def __init__(self):
        self.retry_attempts = 3
        self.retry_delay = 5

    def crawl_company_transactions(self, company: Dict, target_companies: List[Dict],
                                    start_date: datetime, end_date: datetime,
                                    count_per_day: int = 50) -> List[Dict]:
        logger.info(f"开始抓取公司 {company['name']} ({company['code']}) 的交易数据")
        try:
            data_source = MockERPDataSource(company["code"], company["name"])
            transactions = data_source.generate_transactions(
                target_companies, start_date, end_date, count_per_day
            )
            logger.info(f"成功抓取公司 {company['name']} 的 {len(transactions)} 条交易数据")
            return transactions
        except Exception as e:
            logger.error(f"抓取公司 {company['name']} 数据失败: {str(e)}")
            raise

    def crawl_all_companies(self, companies: List[Dict], start_date: datetime,
                            end_date: datetime, count_per_day: int = 50,
                            max_workers: int = 10) -> List[Dict]:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        all_transactions = []
        logger.info(f"开始并发抓取 {len(companies)} 家公司的交易数据")

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_company = {}
            for company in companies:
                target_companies = [c for c in companies if c["code"] != company["code"]]
                if target_companies:
                    future = executor.submit(
                        self.crawl_company_transactions,
                        company, target_companies, start_date, end_date, count_per_day
                    )
                    future_to_company[future] = company

            for future in as_completed(future_to_company):
                company = future_to_company[future]
                try:
                    transactions = future.result()
                    all_transactions.extend(transactions)
                except Exception as e:
                    logger.error(f"处理公司 {company['name']} 时发生错误: {str(e)}")

        logger.info(f"并发抓取完成，共获取 {len(all_transactions)} 条交易数据")
        return all_transactions
