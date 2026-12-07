from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "payment-service"
    policy_service_url: str = "http://policy-service:8000"
    payment_provider: str = "mock"  # open question Q4 – plug a real gateway behind PaymentProvider
