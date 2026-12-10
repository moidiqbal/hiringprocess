from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Hiring Process"
    database_url: str = "sqlite:///./hiringprocess.db"
    llm_provider: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    azure_openai_endpoint: str = ""
    azure_openai_api_version: str = "2024-10-21"
    aws_region: str = ""
    ollama_base_url: str = "http://localhost:11434"
    mcp_servers: str = "[]"


settings = Settings()
