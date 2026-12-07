from decimal import Decimal

from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "policy-service"
    timezone: str = "Asia/Kolkata"
    customer_service_url: str = "http://customer-service:8000"
    premium_service_url: str = "http://premium-service:8000"
    quote_validity_days: int = 30  # BR-POL-3
    max_start_offset_days: int = 60  # BR-POL-9
    policy_require_kyc: bool = False  # open question Q3
    policy_auto_approve_max_si: Decimal = Decimal(0)  # open question Q7 (0 = disabled)
