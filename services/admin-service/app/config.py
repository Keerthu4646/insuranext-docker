from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "admin-service"
    policy_service_url: str = "http://policy-service:8000"
