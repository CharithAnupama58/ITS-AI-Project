"""
Backend/core/config.py
Central settings object loaded from .env
"""
from __future__ import annotations
import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    # App
    APP_NAME: str = os.getenv("APP_NAME", "LeafIQ Enterprise")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    # Database
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: int = int(os.getenv("DB_PORT", 3306))
    DB_NAME: str = os.getenv("DB_NAME", "itea")
    DB_USER: str = os.getenv("DB_USER", "root")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")

    # Groq
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")

    # FastAPI
    API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
    API_PORT: int = int(os.getenv("API_PORT", 8000))
    API_BASE_URL: str = os.getenv("API_BASE_URL", "http://localhost:8000")

    # Auth
    SECRET_KEY: str = os.getenv("SECRET_KEY", "changeme")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 480))

    # Domain constants (Sri Lanka tea industry)
    KEY_TABLES: list = [
        "supplier", "greenleafsupply", "route", "agent",
        "processinfo", "processsettings", "proceedsettings",
        "leaftype", "weighttypededuction", "isues",
        "paymentaddition", "payordersavingdeduction",
        "processhistory", "factory", "location",
        "district", "bank", "user", "company",
        "agenttrans", "agentcalctrans", "routeprocesshistory",
    ]


settings = Settings()
