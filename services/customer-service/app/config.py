from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "customer-service"
    # Keyed hash for KYC ID numbers (BR-CUS-6). Set a long random value from the secret store outside dev.
    kyc_id_pepper: str = "dev-only-kyc-pepper-change-me"
