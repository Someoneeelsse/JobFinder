from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./job_hunter.db"
    demo_mode: bool = False
    http_timeout_seconds: int = 20
    user_agent: str = "AIJobHunter/0.1"
    workday_max_jobs: int = 2000
    detail_fetch_limit: int = 100
    workday_min_interval_seconds: float = 1.0
    workday_cooldown_hours: float = 6.0
    workday_challenge_hours: float = 24.0
    workday_countries: str = ""
    state_dir: str = ".job_hunter_state"
    feeds_file: str = "company_feeds.json"
    fetch_concurrency: int = 8
    workday_parallel_sites: int = 2
    justjoin_pages_per_run: int = 400
    boards_direct_only: bool = True
    justjoin_delay_seconds: float = 1.0
    solidjobs_pages_per_run: int = 400
    solidjobs_delay_seconds: float = 1.0

    llm_provider: str = "ollama"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:8b"
    ollama_num_ctx: int = 8192
    ollama_timeout_seconds: float = 180
    ollama_keep_alive: str = "10m"
    score_concurrency: int = 1
    score_max_per_run: int = 2000
    score_description_chars: int = 12000

    review_model: str = ""
    review_url: str = ""
    review_per_run: int = 30
    review_min_score: int = 55
    review_max_adjustment: int = 15
    review_cv_chars: int = 3000

    salary_rates: str = "EUR=4.25,USD=3.90,GBP=5.00,CHF=4.50"
    salary_b2b_factor: float = 0.8
    salary_hours_per_month: int = 168
    salary_days_per_month: int = 21
    salary_below_penalty: int = 15
    salary_above_bonus: int = 5

    strong_min_score: int = 75

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
