import sys
import json
from datetime import datetime
from loguru import logger
from pathlib import Path


def setup_logger():
    log_dir = Path(__file__).parent.parent / "logs"
    log_dir.mkdir(exist_ok=True)

    logger.remove()

    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level="INFO",
        enqueue=True
    )

    logger.add(
        log_dir / "reconciliation_{time:YYYY-MM-DD}.log",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level="DEBUG",
        rotation="00:00",
        retention="30 days",
        compression="zip",
        enqueue=True,
        encoding="utf-8"
    )

    logger.add(
        log_dir / "error_{time:YYYY-MM-DD}.log",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level="ERROR",
        rotation="00:00",
        retention="90 days",
        compression="zip",
        enqueue=True,
        encoding="utf-8"
    )

    return logger


logger = setup_logger()


def log_operation(operation_type, operator, details, company_code=None, transaction_id=None):
    log_entry = {
        "timestamp": datetime.now().isoformat(),
        "operation_type": operation_type,
        "operator": operator,
        "details": details,
        "company_code": company_code,
        "transaction_id": transaction_id
    }
    logger.info(f"OPERATION: {json.dumps(log_entry, ensure_ascii=False)}")


def log_alert(alert_type, message, severity="warning", metadata=None):
    alert_entry = {
        "timestamp": datetime.now().isoformat(),
        "alert_type": alert_type,
        "message": message,
        "severity": severity,
        "metadata": metadata or {}
    }
    logger.warning(f"ALERT: {json.dumps(alert_entry, ensure_ascii=False)}")
