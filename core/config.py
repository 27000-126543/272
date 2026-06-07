import os
import yaml
from pathlib import Path


class Config:
    _instance = None
    _config = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._load_config()
        return cls._instance

    @classmethod
    def _load_config(cls):
        config_path = Path(__file__).parent.parent / "config.yaml"
        with open(config_path, "r", encoding="utf-8") as f:
            cls._config = yaml.safe_load(f)

    @property
    def database(self):
        return self._config["database"]

    @property
    def reconciliation(self):
        return self._config["reconciliation"]

    @property
    def transfer_pricing(self):
        return self._config["transfer_pricing"]

    @property
    def audit(self):
        return self._config["audit"]

    @property
    def scheduler(self):
        return self._config["scheduler"]

    @property
    def notification(self):
        return self._config["notification"]

    @property
    def system(self):
        return self._config["system"]

    @property
    def companies(self):
        return self._config["companies"]

    def get_company_by_code(self, code):
        for company in self._config["companies"]:
            if company["code"] == code:
                return company
        return None


config = Config()
