from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The first key that is set decides which AI answers. With none, the app uses practice mode.
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_url: str = "https://api.groq.com/openai/v1/chat/completions"
    grok_api_key: str = ""
    grok_model: str = "grok-4.7"
    grok_url: str = "https://api.grok.com/v1/chat/completions"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-helium"
    gemini_url: str = "https://generativelanguage.googleapis.com/v1beta/interactions"
    staff_password: str = ""  # the staff desk stays locked until this is set
    demo_login: bool = True  # lets visitors try the staff desk, but only with their own chats
    allowed_origins: str = "http://localhost:3010"
    turso_database_url: str = ""  # the online database; empty means the local file below
    turso_auth_token: str = ""
    vercel: str = ""  # Vercel sets this itself
    database_path: str = "shop.sqlite"
    refund_days: int = 30
    max_steps: int = 6  # AI requests allowed for one customer message
    max_messages: int = 30  # customer messages allowed in one chat
    hourly_messages: int = 60  # customer messages allowed in the whole shop, so one person can't use up the AI limit
    hourly_chats: int = 60
    # Daily caps. Groq's free plan allows about 100 requests a day, and one message takes 2 to 6.
    visitor_messages: int = 10
    visitor_ai_requests: int = 40
    visitor_chats: int = 10
    network_messages: int = 30  # one internet connection, so a classroom or office can share it
    network_chats: int = 30
    daily_ai_requests: int = 90  # everyone together
    ip_header: str = ""  # set only behind a host that fills this header itself, or visitors could fake it
    allowed_hosts: str = "localhost,127.0.0.1"


settings = Settings()
if settings.vercel:
    settings.ip_header = "x-vercel-forwarded-for"  # Vercel fills this in, so visitors can't fake it
    settings.allowed_hosts = "*"  # Vercel only passes on requests for the app's own addresses
    settings.allowed_origins = ""  # the screens and the API share one address
