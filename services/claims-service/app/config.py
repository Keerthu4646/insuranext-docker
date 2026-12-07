from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "claims-service"
    policy_service_url: str = "http://policy-service:8000"
    # Policy checks (BR-CLM-4): warnings shown to staff, they never block a claim on their own
    health_initial_waiting_days: int = 30
    late_notification_days: int = 30
    customer_service_url: str = "http://customer-service:8000"
    # KYC with a verified ID document is required to file a claim and for an admin to approve it (BR-CLM-10)
    claims_require_kyc: bool = True
