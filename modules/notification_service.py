import json
import uuid
from datetime import datetime
from typing import List, Dict, Optional
import requests
from sqlalchemy.orm import Session
from core.config import config
from core.logger import logger
from models import AlertNotification, OperationLog


class NotificationService:
    def __init__(self, db: Session):
        self.db = db
        self.webhook_url = config.notification["webhook_url"]
        self.alert_channels = config.notification["alert_channels"]

    def send_alert(self, alert_type: str, title: str, message: str,
                   severity: str = "warning", metadata: Optional[Dict] = None,
                   recipient: Optional[str] = None) -> bool:
        alert = AlertNotification(
            alert_type=alert_type,
            severity=severity,
            title=title,
            message=message,
            recipient=recipient,
            metadata_json=json.dumps(metadata or {}, ensure_ascii=False),
            created_at=datetime.now()
        )
        self.db.add(alert)
        self.db.flush()

        success = False
        if "wechat_work" in self.alert_channels:
            success = self._send_wechat_work(title, message, severity)

        if success:
            alert.is_sent = 1
            alert.sent_at = datetime.now()

        self.db.commit()

        if success:
            logger.info(f"预警推送成功: {title}")
        else:
            logger.warning(f"预警推送失败: {title}")

        return success

    def _send_wechat_work(self, title: str, message: str, severity: str) -> bool:
        try:
            color_map = {
                "info": "#1f77b4",
                "warning": "#ff7f0e",
                "high": "#d62728",
                "critical": "#9400d3"
            }
            color = color_map.get(severity, "#1f77b4")

            content = f"""<font color="{color}">**{title}**</font>
> **时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
> **详情**: {message}
"""
            payload = {
                "msgtype": "markdown",
                "markdown": {
                    "content": content
                }
            }

            response = requests.post(
                self.webhook_url,
                json=payload,
                timeout=10
            )

            result = response.json()
            return result.get("errcode") == 0

        except Exception as e:
            logger.error(f"企业微信推送失败: {str(e)}")
            return False

    def send_batch_alerts(self, alerts: List[Dict]) -> int:
        success_count = 0
        for alert in alerts:
            if self.send_alert(
                alert_type=alert.get("type", "general"),
                title=alert.get("title", "系统通知"),
                message=alert.get("message", ""),
                severity=alert.get("severity", "warning"),
                metadata=alert.get("metadata"),
                recipient=alert.get("recipient")
            ):
                success_count += 1
        return success_count

    def get_unsent_alerts(self) -> List[AlertNotification]:
        return self.db.query(AlertNotification).filter(
            AlertNotification.is_sent == 0
        ).order_by(AlertNotification.created_at).all()

    def retry_unsent_alerts(self) -> int:
        unsent = self.get_unsent_alerts()
        success_count = 0

        for alert in unsent:
            try:
                if self._send_wechat_work(alert.title, alert.message, alert.severity):
                    alert.is_sent = 1
                    alert.sent_at = datetime.now()
                    success_count += 1
            except Exception as e:
                logger.error(f"重试发送预警失败 {alert.id}: {str(e)}")

        if success_count > 0:
            self.db.commit()

        logger.info(f"重试发送预警完成，成功: {success_count}/{len(unsent)}")
        return success_count


class AuditLogService:
    def __init__(self, db: Session):
        self.db = db

    def log_operation(self, operation_type: str, operator: str, details: str,
                      company_code: Optional[str] = None,
                      transaction_id: Optional[int] = None,
                      ticket_id: Optional[int] = None,
                      ip_address: Optional[str] = None) -> OperationLog:
        log = OperationLog(
            operation_type=operation_type,
            operator=operator,
            company_code=company_code,
            transaction_id=transaction_id,
            ticket_id=ticket_id,
            details=details,
            ip_address=ip_address,
            created_at=datetime.now()
        )
        self.db.add(log)
        self.db.commit()
        return log

    def query_logs(self,
                   operation_type: Optional[str] = None,
                   operator: Optional[str] = None,
                   company_code: Optional[str] = None,
                   start_date: Optional[datetime] = None,
                   end_date: Optional[datetime] = None,
                   limit: int = 1000) -> List[OperationLog]:
        query = self.db.query(OperationLog)

        if operation_type:
            query = query.filter(OperationLog.operation_type == operation_type)
        if operator:
            query = query.filter(OperationLog.operator == operator)
        if company_code:
            query = query.filter(OperationLog.company_code == company_code)
        if start_date:
            query = query.filter(OperationLog.created_at >= start_date)
        if end_date:
            query = query.filter(OperationLog.created_at < end_date)

        return query.order_by(OperationLog.created_at.desc()).limit(limit).all()

    def get_operation_statistics(self, start_date: datetime,
                                  end_date: datetime) -> Dict:
        logs = self.query_logs(start_date=start_date, end_date=end_date)

        stats = {
            "total_operations": len(logs),
            "by_type": {},
            "by_operator": {},
            "by_company": {}
        }

        for log in logs:
            stats["by_type"][log.operation_type] = stats["by_type"].get(log.operation_type, 0) + 1
            stats["by_operator"][log.operator] = stats["by_operator"].get(log.operator, 0) + 1
            if log.company_code:
                stats["by_company"][log.company_code] = stats["by_company"].get(log.company_code, 0) + 1

        return stats
