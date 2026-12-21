from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./dev.db"
    jwt_secret: str = "CHANGE-ME-INSECURE-DEFAULT-DO-NOT-USE-IN-PRODUCTION"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    refresh_token_expire_days: int = 30
    frontend_origin: str = "http://localhost:5173"
    environment: str = "development"
    max_login_attempts: int = 5
    lockout_minutes: int = 15

    # E-mail (opcional). Se smtp_host ficar vazio, o sistema simplesmente não
    # tenta enviar e-mail — os avisos continuam funcionando normalmente só no painel.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_from_nome: str = "Suporte Técnico"

    # Teams via Power Automate (opcional). Aqui o Power Automate é quem
    # busca os avisos pendentes periodicamente (não o contrário) — evita
    # todo o imbróglio de OAuth exigido pra CHAMAR um fluxo de fora. Só
    # precisa de uma chave simples, que o próprio Power Automate manda de
    # volta num cabeçalho a cada consulta.
    teams_api_key: str = ""

    # Integração (só leitura) com o Checkpoint, que roda no mesmo servidor.
    # Sem a chave, a Gestão de Custos continua funcionando com volume digitado.
    checkpoint_base_url: str = "http://127.0.0.1:8005"
    checkpoint_api_key: str = ""


settings = Settings()
