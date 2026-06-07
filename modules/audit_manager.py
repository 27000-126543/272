import uuid
import json
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from decimal import Decimal
from sqlalchemy.orm import Session
from core.config import config
from core.logger import logger, log_operation, log_alert
from models import MonthlyReport, AuditTask


class AuditManager:
    def __init__(self, db: Session):
        self.db = db
        self.consecutive_months = config.audit["consecutive_months_threshold"]
        self.diff_rate_trigger = Decimal(str(config.audit["difference_rate_trigger"]))

    def check_and_trigger_audits(self) -> List[AuditTask]:
        companies = config.companies
        triggered_audits = []

        for company in companies:
            if self._needs_audit(company["code"]):
                existing_audit = self.db.query(AuditTask).filter(
                    AuditTask.company_code == company["code"],
                    AuditTask.status.in_(["pending", "in_progress"])
                ).first()

                if not existing_audit:
                    audit = self._create_audit_task(company)
                    triggered_audits.append(audit)
                    logger.info(f"公司 {company['code']} 触发专项审计")
                else:
                    logger.info(f"公司 {company['code']} 已有进行中的审计任务")

        return triggered_audits

    def _needs_audit(self, company_code: str) -> bool:
        reports = self.db.query(MonthlyReport).filter(
            MonthlyReport.company_code == company_code
        ).order_by(
            MonthlyReport.report_year.desc(),
            MonthlyReport.report_month.desc()
        ).limit(self.consecutive_months).all()

        if len(reports) < self.consecutive_months:
            return False

        consecutive_high = 0
        for report in reports:
            if report.avg_difference_rate and report.avg_difference_rate >= self.diff_rate_trigger:
                consecutive_high += 1
            else:
                break

        return consecutive_high >= self.consecutive_months

    def _create_audit_task(self, company: Dict) -> AuditTask:
        now = datetime.now()
        audit_no = f"AUD-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

        end_period = f"{now.year}-{now.month:02d}"
        start_month = now.month - self.consecutive_months
        start_year = now.year
        if start_month <= 0:
            start_month += 12
            start_year -= 1
        start_period = f"{start_year}-{start_month:02d}"

        trigger_reason = f"连续{self.consecutive_months}个月差异率超过{float(self.diff_rate_trigger):.0%}"

        checklist = self._generate_checklist(company["code"])

        audit = AuditTask(
            audit_no=audit_no,
            company_code=company["code"],
            trigger_reason=trigger_reason,
            start_period=start_period,
            end_period=end_period,
            status="pending",
            assigned_auditor="内部审计部",
            checklist=json.dumps(checklist, ensure_ascii=False),
            created_at=now
        )

        self.db.add(audit)
        self.db.commit()

        log_operation(
            "create_audit",
            "system",
            f"创建专项审计 {audit_no}，公司: {company['code']}，原因: {trigger_reason}",
            company_code=company["code"]
        )

        log_alert(
            "audit_triggered",
            f"公司 {company['code']} ({company.get('name', '')}) 触发专项审计: {trigger_reason}",
            severity="high",
            metadata={
                "audit_no": audit_no,
                "company_code": company["code"],
                "start_period": start_period,
                "end_period": end_period
            }
        )

        return audit

    def _generate_checklist(self, company_code: str) -> List[Dict]:
        return [
            {
                "id": 1,
                "category": "交易真实性",
                "items": [
                    "检查关联交易合同的真实性和完整性",
                    "核对交易发票与合同、入库单的一致性",
                    "验证交易对手是否为真实关联方",
                    "抽查大额交易的资金流向"
                ]
            },
            {
                "id": 2,
                "category": "定价合理性",
                "items": [
                    "分析转让定价方法是否符合独立交易原则",
                    "对比同期非关联交易价格",
                    "检查利润率与同行业可比公司对比",
                    "核实成本分摊协议的执行情况"
                ]
            },
            {
                "id": 3,
                "category": "账务处理",
                "items": [
                    "检查关联交易的会计科目核算是否正确",
                    "核对关联交易披露是否完整",
                    "验证内部抵消分录的准确性",
                    "检查往来款项对账差异原因"
                ]
            },
            {
                "id": 4,
                "category": "合规性",
                "items": [
                    "检查关联交易是否经过适当审批",
                    "核实是否符合集团内部交易管理制度",
                    "检查税务申报中关联交易披露",
                    "验证同期资料准备情况"
                ]
            },
            {
                "id": 5,
                "category": "差异分析",
                "items": [
                    "分析连续三个月差异率超标的具体原因",
                    "识别差异金额最大的交易类型",
                    "检查是否存在系统数据问题",
                    "评估对账流程执行有效性"
                ]
            }
        ]

    def get_audit_tasks(self, status: Optional[str] = None,
                        company_code: Optional[str] = None) -> List[AuditTask]:
        query = self.db.query(AuditTask)

        if status:
            query = query.filter(AuditTask.status == status)
        if company_code:
            query = query.filter(AuditTask.company_code == company_code)

        return query.order_by(AuditTask.created_at.desc()).all()

    def update_audit_status(self, audit_no: str, status: str,
                            findings: Optional[str] = None,
                            conclusion: Optional[str] = None,
                            updated_by: str = "system") -> bool:
        audit = self.db.query(AuditTask).filter(AuditTask.audit_no == audit_no).first()

        if not audit:
            logger.error(f"审计任务 {audit_no} 不存在")
            return False

        audit.status = status
        if findings:
            audit.findings = findings
        if conclusion:
            audit.conclusion = conclusion

        if status == "in_progress" and not audit.started_at:
            audit.started_at = datetime.now()
        elif status == "completed":
            audit.completed_at = datetime.now()

        self.db.commit()

        log_operation(
            "update_audit",
            updated_by,
            f"更新审计任务 {audit_no} 状态为 {status}",
            company_code=audit.company_code
        )

        return True

    def get_audit_checklist(self, audit_no: str) -> Optional[List[Dict]]:
        audit = self.db.query(AuditTask).filter(AuditTask.audit_no == audit_no).first()

        if not audit or not audit.checklist:
            return None

        try:
            return json.loads(audit.checklist)
        except json.JSONDecodeError:
            return None

    def assign_auditor(self, audit_no: str, auditor: str, assigned_by: str = "system") -> bool:
        audit = self.db.query(AuditTask).filter(AuditTask.audit_no == audit_no).first()

        if not audit:
            return False

        audit.assigned_auditor = auditor
        self.db.commit()

        log_operation(
            "assign_auditor",
            assigned_by,
            f"审计任务 {audit_no} 分配给 {auditor}",
            company_code=audit.company_code
        )

        return True
