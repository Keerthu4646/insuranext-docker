from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "notification-service"
    notification_email_provider: str = "console"  # console | smtp  (open question Q5)
    notification_sms_provider: str = "console"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "no-reply@insuranext.example"
