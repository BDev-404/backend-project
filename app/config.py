import os

from dotenv import load_dotenv

load_dotenv()


def _env_bool(name, default):
    value = os.getenv(name)
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value")


class Config:
    TESTING = False
    DEBUG = _env_bool("DEBUG", False)
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///dev.db")
    SQLALCHEMY_DATABASE_URI = DATABASE_URL
    JWT_SECRET = os.getenv("JWT_SECRET")
    JWT_ACCESS_TOKEN_SECONDS = int(os.getenv("JWT_ACCESS_TOKEN_SECONDS", "3600"))
    MIGRATIONS_DIR = os.getenv("MIGRATIONS_DIR", "migrations")
    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")


class DevelopmentConfig(Config):
    DEBUG = _env_bool("DEBUG", True)


class TestingConfig(Config):
    TESTING = True
    DEBUG = _env_bool("DEBUG", True)
    DATABASE_URL = "sqlite:///test_protocols.db"
    SQLALCHEMY_DATABASE_URI = DATABASE_URL
    JWT_SECRET = os.getenv("JWT_SECRET")
    JWT_ACCESS_TOKEN_SECONDS = int(
        os.getenv("JWT_ACCESS_TOKEN_SECONDS", "3600")
    )


class ProductionConfig(Config):
    DATABASE_URL = os.getenv("DATABASE_URL")
    SQLALCHEMY_DATABASE_URI = DATABASE_URL
    JWT_SECRET = os.getenv("JWT_SECRET")