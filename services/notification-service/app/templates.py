"""Default notification templates (seeded once; admins edit them via the API)."""

DEFAULT_TEMPLATES: dict[str, dict] = {
    "policy.submitted": {
        "subject": "We received your $product policy application",
        "body": "Dear $full_name, your $product application ($policy_id) is under review. We will notify you once a decision is made.",
        "channels": ["IN_APP", "EMAIL"],
    },
    "policy.approved": {
        "subject": "Your $product policy is approved – complete payment",
        "body": "Dear $full_name, your $product policy application has been approved. Pay the first installment of INR $installment_amount to activate cover.",
        "sms_body": "InsuraNext: your $product policy is approved. Pay INR $installment_amount to activate.",
        "channels": ["IN_APP", "EMAIL", "SMS"],
    },
    "policy.rejected": {
        "subject": "Update on your $product policy application",
        "body": "Dear $full_name, we are unable to offer cover for application $policy_id. Reason: $decision_reason",
        "channels": ["IN_APP", "EMAIL"],
    },
    "policy.activated": {
        "subject": "Policy $policy_number is active",
        "body": "Dear $full_name, your $product policy $policy_number is active from $start_date to $end_date. Your policy schedule is available in Documents.",
        "sms_body": "InsuraNext: policy $policy_number is active from $start_date.",
        "channels": ["IN_APP", "EMAIL", "SMS"],
    },
    "policy.cancelled": {
        "subject": "Your $product policy was cancelled",
        "body": "Dear $full_name, policy $policy_id has been cancelled. Reason: $cancelled_reason",
        "channels": ["IN_APP", "EMAIL"],
    },
    "payment.completed": {
        "subject": "Payment received – INR $amount",
        "body": "Dear $full_name, we received INR $amount for policy $policy_id (ref $id). Thank you.",
        "channels": ["IN_APP", "EMAIL"],
    },
    "payment.failed": {
        "subject": "Payment failed",
        "body": "Dear $full_name, your payment of INR $amount for policy $policy_id failed: $failure_reason. Please try again.",
        "channels": ["IN_APP", "EMAIL"],
    },
    "payment.refunded": {
        "subject": "Refund processed – INR $amount",
        "body": "Dear $full_name, INR $amount for payment $id has been refunded. Reason: $refund_reason",
        "channels": ["IN_APP", "EMAIL"],
    },
    "claim.submitted": {
        "subject": "We received your claim $claim_number",
        "body": "Dear $full_name, we received your claim $claim_number for INR $amount_claimed on policy $policy_number. We will update you as it is reviewed.",
        "channels": ["IN_APP", "EMAIL"],
    },
    "claim.info_requested": {
        "subject": "Action needed on claim $claim_number",
        "body": "Dear $full_name, we need more information to process claim $claim_number: $info_request Please reply from the Claims page.",
        "sms_body": "InsuraNext: we need more information for claim $claim_number. Please check the Claims page.",
        "channels": ["IN_APP", "EMAIL", "SMS"],
    },
    "claim.approved": {
        "subject": "Claim $claim_number approved – INR $approved_amount",
        "body": (
            "Dear $full_name, your claim $claim_number is approved for INR $approved_amount. "
            "Payment reaches your registered bank account within 7 working days. The decision letter is in Documents."
        ),
        "sms_body": "InsuraNext: claim $claim_number approved for INR $approved_amount.",
        "channels": ["IN_APP", "EMAIL", "SMS"],
    },
    "claim.rejected": {
        "subject": "Decision on claim $claim_number",
        "body": "Dear $full_name, we are unable to pay claim $claim_number. Reason: $decision_reason The decision letter is in Documents.",
        "channels": ["IN_APP", "EMAIL"],
    },
    "claim.withdrawn": {
        "subject": "Claim $claim_number withdrawn",
        "body": "Dear $full_name, your claim $claim_number has been withdrawn as requested.",
        "channels": ["IN_APP"],
    },
    "document.generated": {
        "subject": "New document: $title",
        "body": 'A new document "$title" is available in your Documents section.',
        "channels": ["IN_APP"],
    },
    "broadcast": {"subject": "$subject", "body": "$body", "channels": ["IN_APP"]},
}
