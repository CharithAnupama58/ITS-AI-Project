"""
Backend/core/config.py
Central settings object loaded from .env
"""
from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).parent.parent.parent


class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "LeafIQ Enterprise")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: int = int(os.getenv("DB_PORT", 3306))
    DB_NAME: str = os.getenv("DB_NAME", "bought_leaf_db")
    DB_USER: str = os.getenv("DB_USER", "root")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")

    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")

    API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
    API_PORT: int = int(os.getenv("API_PORT", 8000))
    API_BASE_URL: str = os.getenv("API_BASE_URL", "http://localhost:8000")

    SECRET_KEY: str = os.getenv("SECRET_KEY", "changeme")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 480))

    # Schema CSV — single source of truth for all 125 tables / 1,485 columns
    SCHEMA_CSV_PATH: Path = PROJECT_ROOT / "data" / "schema.csv"

    # Max tables injected per SQL Agent prompt (Groq token budget)
    MAX_SCHEMA_TABLES_PER_PROMPT: int = 8

    # Fallback table list when keyword search returns nothing
    KEY_TABLES: list = [
        "supplier", "greenleafsupply", "gleafsupply_has_weightdeduction",
        "leaftype", "weighttypededuction",
        "route", "agent", "agentb", "agenttrans", "agentcalctrans",
        "processinfo", "processsettings", "proceedsettings",
        "processhistory", "routeprocesshistory", "fullprocesshistory",
        "isues", "isuessuspend", "subissuestype", "mainissuestype",
        "paymentaddition", "subaddditontype", "mainadditiontype",
        "payordersavingdeduction", "savingsubdeduction", "savingmaindeduction",
        "factory", "location", "district", "ds_division", "gs_division",
        "ti_division", "teasociety",
        "bank", "bankcategory", "user", "company", "organization",
        "leaf_supplier_details", "leaf_supplier_details_has_factory",
        "landtype", "land_owner",
        "extrapayments", "extrapayments_has_supplier",
        "transporttypes", "supplier_has_transporttypes",
        "suppliergroup", "supplier_has_group", "suppliertags",
        "thirdpartycompany", "supplier_thirdpartycom_priority",
    ]


settings = Settings()
