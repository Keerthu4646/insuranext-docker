from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "premium-service"
    premium_maker_checker: bool = True  # BR-PRM-2
