from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class ScoringSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mysql_host: str = "localhost"
    mysql_port: int = 3306
    mysql_user: str = "fraud_user"
    mysql_password: str = "fraud_pass"
    mysql_database: str = "fraud_detection"

    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_password: str = ""

    kafka_bootstrap_servers: str = "localhost:9092"

    model_dir: str = "/app/models"
    rules_cache_ttl: int = 30  # seconds

    # Circuit breaker
    cb_failure_threshold: int = 5
    cb_recovery_timeout: int = 30

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}?charset=utf8mb4"
        )

    @property
    def redis_url(self) -> str:
        if self.redis_password:
            return f"redis://:{self.redis_password}@{self.redis_host}:{self.redis_port}/0"
        return f"redis://{self.redis_host}:{self.redis_port}/0"


@lru_cache
def get_settings() -> ScoringSettings:
    return ScoringSettings()
