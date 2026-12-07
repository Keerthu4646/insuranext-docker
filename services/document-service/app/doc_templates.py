"""Versioned document templates (BR-DOC-1/2).

Every document type has a FIXED ordered list of section ids so documents are structurally
identical and retrieval citations stay stable. Bump TEMPLATE_VERSION on any wording/structure
change; old documents keep the version they were generated with.
"""

from __future__ import annotations

from typing import Any

TEMPLATE_VERSION = "1.1"  # 1.1: richer product terms (limits, add-ons, claim documents, renewal, complaints, FAQ, glossary)

SECTION_IDS: dict[str, list[str]] = {
    "QUOTE": ["summary", "parties", "coverage", "premium", "validity", "terms"],
    "POLICY_SCHEDULE": ["summary", "parties", "coverage", "period", "premium", "payment", "terms", "contact"],
    "NOTICE": ["summary", "decision", "next_steps", "contact"],
    "RECEIPT": ["summary", "payment", "policy", "contact"],
    "CLAIM_DECISION": ["summary", "claim", "decision", "settlement", "contact"],
    "PRODUCT_TERMS": [
        "overview",
        "coverage",
        "limits",
        "add_ons",
        "exclusions",
        "waiting_periods",
        "claims",
        "claim_documents",
        "renewal",
        "cancellation",
        "grievance",
        "faq",
        "glossary",
    ],
}

PRODUCT_NAMES = {"HEALTH": "Health Shield", "MOTOR": "Motor Secure", "LIFE": "Term Life Protect"}


def inr(v: Any) -> str:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"INR {n:,.2f}"


def _sec(sid: str, title: str, content: str) -> dict[str, str]:
    return {"id": sid, "title": title, "content": content.strip()}


def _premium_lines(b: dict[str, Any]) -> str:
    load = ", ".join(f"{k.replace('_', ' ')} +{float(v) * 100:.0f}%" for k, v in (b.get("loadings") or {}).items()) or "none"
    disc = ", ".join(f"{k.replace('_', ' ')} -{float(v) * 100:.0f}%" for k, v in (b.get("discounts") or {}).items()) or "none"
    return (
        f"- Rule set version: {b.get('rule_set_version')}\n"
        f"- Base premium: {inr(b.get('base_premium'))} (age factor {b.get('age_factor')}, age {b.get('age')})\n"
        f"- Loadings: {load}\n- Discounts: {disc}\n"
        f"- Net annual premium: {inr(b.get('net_annual_premium'))}"
        f"{' (minimum premium applied)' if b.get('min_premium_applied') else ''}\n"
        f"- GST ({float(b.get('tax_rate', 0)) * 100:.0f}%): {inr(b.get('tax_amount'))}\n"
        f"- Gross annual premium: {inr(b.get('gross_annual_premium'))}\n"
        f"- Installment ({b.get('payment_frequency')}): {inr(b.get('installment_amount'))} × {b.get('installments_per_year')} per year"
    )


def _coverage(p: dict[str, Any]) -> str:
    lines = [
        f"- Product: {PRODUCT_NAMES.get(p['product'], p['product'])} ({p['product']})",
        f"- Sum insured: {inr(p['sum_insured'])}",
        f"- Term: {p['term_years']} year(s)",
    ]
    if p.get("motor"):
        m = p["motor"]
        lines.append(
            f"- Vehicle: {m.get('make_model')} ({m.get('registration_number')}), age {m.get('vehicle_age_years')} yrs, claim-free years {m.get('claim_free_years')}"
        )
    return "\n".join(lines)


def _parties(p: dict[str, Any], insurer: str) -> str:
    ins = p.get("insured") or {}
    flags = [f for f, on in (("smoker", ins.get("smoker")), ("hazardous occupation", ins.get("hazardous_occupation"))) if on]
    if ins.get("pre_existing_conditions"):
        flags.append("pre-existing conditions declared: " + ", ".join(ins["pre_existing_conditions"]))
    return (
        f"- Insurer: {insurer}\n- Policyholder (customer id): {p['customer_id']}\n"
        f"- Insured: {ins.get('full_name', 'n/a')}, born {ins.get('date_of_birth', 'n/a')}\n"
        f"- Declared risk factors: {', '.join(flags) if flags else 'none'}"
    )


def _contact(cfg) -> str:
    return f"Questions? Email {cfg.support_email} or call {cfg.support_phone}. Quote your policy or reference number."


def quote_doc(q: dict[str, Any], cfg) -> tuple[str, list[dict]]:
    name = PRODUCT_NAMES.get(q["product"], q["product"])
    return f"Quote – {name} – {q['id'][:8]}", [
        _sec(
            "summary",
            "Summary",
            f"Quote {q['id']} for {name}: sum insured {inr(q['sum_insured'])}, term {q['term_years']} year(s), "
            f"{q['payment_frequency'].lower()} installment {inr(q['installment_amount'])}. Valid until {q['valid_until']}.",
        ),
        _sec("parties", "Parties", _parties(q, cfg.insurer_name)),
        _sec("coverage", "Coverage", _coverage(q)),
        _sec("premium", "Premium breakdown", _premium_lines(q["premium_breakdown"])),
        _sec(
            "validity",
            "Validity",
            f"This quote is valid until {q['valid_until']} and is subject to underwriting review after purchase. "
            "Prices are fixed for the validity period even if premium rules change.",
        ),
        _sec("terms", "Terms", f"Cover is governed by the {name} product terms (document type PRODUCT_TERMS, product {q['product']})."),
    ]


def schedule_doc(p: dict[str, Any], cfg) -> tuple[str, list[dict]]:
    name = PRODUCT_NAMES.get(p["product"], p["product"])
    return f"Policy Schedule – {p['policy_number']}", [
        _sec(
            "summary", "Summary", f"Policy {p['policy_number']} ({name}) is ACTIVE. Sum insured {inr(p['sum_insured'])}, cover from {p['start_date']} to {p['end_date']}."
        ),
        _sec("parties", "Parties", _parties(p, cfg.insurer_name)),
        _sec("coverage", "Coverage", _coverage(p)),
        _sec("period", "Period of insurance", f"- Start date: {p['start_date']}\n- End date: {p['end_date']}\n- Paid until: {p['paid_until']}"),
        _sec("premium", "Premium", _premium_lines(p["premium_breakdown"])),
        _sec(
            "payment",
            "Payment schedule",
            f"{p['payment_frequency'].title()} installments of {inr(p['installment_amount'])}. "
            f"Cover is paid until {p['paid_until']}; pay each installment before that date to keep the policy in force.",
        ),
        _sec(
            "terms",
            "Terms",
            f"This schedule forms part of the contract together with the {name} product terms. Statements in the application are the basis of this contract.",
        ),
        _sec("contact", "Contact", _contact(cfg)),
    ]


def notice_doc(p: dict[str, Any], approved: bool, cfg) -> tuple[str, list[dict]]:
    name = PRODUCT_NAMES.get(p["product"], p["product"])
    if approved:
        decision = f"Your application for {name} (policy id {p['id']}) was APPROVED."
        nxt = f"Pay the first installment of {inr(p['installment_amount'])} to activate cover. Cover starts on the later of {p['requested_start_date']} and the payment date."
    else:
        decision = f"Your application for {name} (policy id {p['id']}) was REJECTED. Reason: {p.get('decision_reason') or 'not specified'}."
        nxt = "No premium has been charged. You may request a new quote with updated information or contact support."
    return f"Underwriting Notice – {'Approved' if approved else 'Rejected'} – {p['id'][:8]}", [
        _sec("summary", "Summary", decision),
        _sec("decision", "Decision", f"Decision: {'APPROVED' if approved else 'REJECTED'} on {p.get('decided_at') or 'n/a'}."),
        _sec("next_steps", "Next steps", nxt),
        _sec("contact", "Contact", _contact(cfg)),
    ]


def receipt_doc(pay: dict[str, Any], ref: dict[str, Any] | None, cfg) -> tuple[str, list[dict]]:
    pol = f"{ref.get('policy_number') or pay['policy_id']} ({ref.get('product')})" if ref else pay["policy_id"]
    return f"Payment Receipt – {pay['id'][:8]}", [
        _sec("summary", "Summary", f"Received {inr(pay['amount'])} on {pay.get('paid_at')} for policy {pol}."),
        _sec(
            "payment",
            "Payment",
            f"- Payment id: {pay['id']}\n- Amount: {inr(pay['amount'])} {pay.get('currency', 'INR')}\n"
            f"- Method: {pay.get('method_masked')}\n- Provider reference: {pay.get('provider_ref')}",
        ),
        _sec("policy", "Policy", f"Applied to policy {pol}."),
        _sec("contact", "Contact", _contact(cfg)),
    ]


CLAIM_TYPE_LABELS = {
    "HOSPITALISATION": "hospitalisation",
    "DAY_CARE": "day-care procedure",
    "PRE_POST_HOSPITALISATION": "pre/post-hospitalisation expenses",
    "ACCIDENT_DAMAGE": "accident damage",
    "THEFT": "theft",
    "NATURAL_CALAMITY": "natural calamity",
    "THIRD_PARTY": "third-party liability",
    "DEATH": "death benefit",
    "TERMINAL_ILLNESS": "terminal illness benefit",
}


def claim_decision_doc(c: dict[str, Any], approved: bool, cfg) -> tuple[str, list[dict]]:
    name = PRODUCT_NAMES.get(c["product"], c["product"])
    kind = CLAIM_TYPE_LABELS.get(c["claim_type"], c["claim_type"].lower())
    if approved:
        summary = f"Your {kind} claim {c['claim_number']} on policy {c['policy_number']} ({name}) is APPROVED for {inr(c['approved_amount'])}."
        settlement = (
            f"{inr(c['approved_amount'])} will be paid to your registered bank account within 7 working days. "
            "If the approved amount is lower than the amount claimed, the reason is given under Decision."
        )
    else:
        summary = f"Your {kind} claim {c['claim_number']} on policy {c['policy_number']} ({name}) is REJECTED."
        settlement = (
            "No payment will be made for this claim. If you disagree, reply to this decision with any new information, "
            f"or follow the complaints procedure in the {name} product terms."
        )
    return f"Claim Decision – {c['claim_number']}", [
        _sec("summary", "Summary", summary),
        _sec(
            "claim",
            "Claim details",
            f"- Claim number: {c['claim_number']}\n- Policy: {c['policy_number']} ({name})\n- Claim type: {kind}\n"
            f"- Incident date: {c['incident_date']}\n- Amount claimed: {inr(c['amount_claimed'])}",
        ),
        _sec(
            "decision",
            "Decision",
            f"- Decision: {'APPROVED' if approved else 'REJECTED'}\n"
            + (f"- Approved amount: {inr(c['approved_amount'])}\n" if approved else "")
            + f"- Reason: {c.get('decision_reason') or 'not specified'}",
        ),
        _sec("settlement", "Payment and next steps", settlement),
        _sec("contact", "Contact", _contact(cfg)),
    ]


_GRIEVANCE = (
    "- Step 1: Contact InsuraNext support by email or phone (see Contact on your schedule); we acknowledge within 24 hours.\n"
    "- Step 2: If you are not satisfied, write to the Grievance Officer at grievance@insuranext.example. We resolve complaints within 14 days.\n"
    "- Step 3: If the complaint is still unresolved after 14 days, or you disagree with our reply, you may approach the Insurance Ombudsman "
    "for your area free of charge, within one year of our final reply."
)

PRODUCT_TERMS: dict[str, dict[str, str]] = {
    "HEALTH": {
        "overview": (
            "Health Shield reimburses or pays directly (cashless) for medically necessary in-patient hospitalisation of the insured, "
            "up to the sum insured per policy year. Cover applies at any registered hospital in India; cashless service is available at network hospitals."
        ),
        "coverage": (
            "- In-patient hospitalisation of more than 24 hours, including room, nursing, ICU, surgeon, anaesthesia, medicines and diagnostics.\n"
            "- Day-care procedures that need less than 24 hours because of modern technology (for example cataract surgery, dialysis, chemotherapy).\n"
            "- Pre-hospitalisation expenses for 30 days before admission and post-hospitalisation expenses for 60 days after discharge.\n"
            "- Road ambulance charges up to INR 2,000 per hospitalisation.\n"
            "- AYUSH in-patient treatment at a government-recognised hospital, up to the sum insured.\n"
            "- Organ donor's hospitalisation expenses for a covered transplant."
        ),
        "limits": (
            "- Room rent: single private room. Choosing a higher room category reduces all associated charges proportionately.\n"
            "- Co-payment: none if the insured is under 60 at entry; 10% of each claim if the insured is 60 or older at entry.\n"
            "- Cataract: up to INR 40,000 per eye per policy year.\n"
            "- Maximum claim in a policy year: the sum insured shown on the policy schedule."
        ),
        "add_ons": (
            "Optional covers, available at purchase or renewal for extra premium:\n"
            "- Restore Benefit: the sum insured is restored once a year if it is used up by claims.\n"
            "- Room Rent Waiver: removes the room category limit.\n"
            "- OPD Cover: doctor consultations and pharmacy bills up to INR 5,000 a year."
        ),
        "exclusions": (
            "Not covered:\n"
            "- Cosmetic or aesthetic treatment, unless needed after an accident.\n"
            "- Injuries from self-harm, alcohol or drug abuse.\n"
            "- Experimental or unproven treatment.\n"
            "- Outpatient consultations and pharmacy bills (unless OPD Cover is added).\n"
            "- Pre-existing conditions during their waiting period.\n"
            "- Maternity and newborn expenses.\n"
            "- War, nuclear risks and participation in hazardous sports."
        ),
        "waiting_periods": (
            "- Initial waiting period: 30 days from policy start for any illness. Accidents are covered from day one.\n"
            "- Pre-existing conditions declared at purchase: covered after 36 months of continuous cover.\n"
            "- Specified illnesses (for example hernia, cataract, joint replacement, kidney stones): covered after 24 months of continuous cover.\n"
            "- Waiting periods already served are not restarted when you renew on time."
        ),
        "claims": (
            "Cashless claims: show your policy number at the network hospital's insurance desk. Inform us at least 48 hours before a planned "
            "admission, or within 24 hours of an emergency admission. The hospital sends the pre-authorisation request; we respond within 1 hour "
            "for emergencies and within 24 hours otherwise.\n\n"
            "Reimbursement claims: pay the hospital, then submit the claim within 30 days of discharge. We settle within 30 days of receiving all documents."
        ),
        "claim_documents": (
            "- Completed claim form signed by the policyholder.\n"
            "- Discharge summary and all hospital bills with payment receipts.\n"
            "- Doctor's prescriptions, investigation and diagnostic reports.\n"
            "- Pharmacy bills with prescriptions.\n"
            "- Photo identity proof and a cancelled cheque for bank transfer of the claim amount.\n"
            "- For accidents: copy of the police report (FIR) or medico-legal certificate, if one was made."
        ),
        "renewal": (
            "The policy is renewable for life. Renew before the end date shown on the schedule; a grace period of 30 days is allowed, "
            "but claims for treatment during the grace period are not payable. No-claim years increase the sum insured by 10% per year, "
            "up to a maximum of 50%, at no extra premium."
        ),
        "cancellation": (
            "Free-look period: 30 days from policy start. If you cancel in this period you get a full refund, less stamp duty and the cost "
            "of any medical tests. After the free-look period you may cancel at any time and receive a pro-rata refund of premium "
            "for the unexpired period, provided no claim has been made."
        ),
        "grievance": _GRIEVANCE,
        "faq": (
            "- Q: Can I get cashless treatment at any hospital? A: Cashless is available at network hospitals. At other hospitals pay first and claim reimbursement.\n"
            "- Q: Is my diabetes covered? A: A pre-existing condition declared at purchase is covered after 36 months of continuous cover.\n"
            "- Q: Does the policy cover COVID-19 or dengue? A: Yes, hospitalisation for any illness is covered after the initial 30-day waiting period.\n"
            "- Q: Are tax benefits available? A: Premiums may qualify for deduction under Section 80D of the Income Tax Act; check with your tax adviser."
        ),
        "glossary": (
            "- Sum insured: the maximum amount we pay in a policy year.\n"
            "- Cashless: the insurer pays the network hospital directly.\n"
            "- Co-payment: the share of each claim that you pay yourself.\n"
            "- Pre-existing condition: an illness or injury diagnosed or treated within 48 months before the policy started.\n"
            "- Network hospital: a hospital that has an agreement with us for cashless treatment."
        ),
    },
    "MOTOR": {
        "overview": (
            "Motor Secure is a comprehensive private car policy. It covers damage to your own vehicle up to the Insured Declared Value (IDV) "
            "and your legal liability to third parties, as required by the Motor Vehicles Act."
        ),
        "coverage": (
            "- Own damage from accidents, fire, explosion, self-ignition and lightning.\n"
            "- Theft of the vehicle, burglary and housebreaking.\n"
            "- Natural calamities: flood, cyclone, storm, earthquake and landslide.\n"
            "- Riots, strikes and malicious damage.\n"
            "- Damage in transit by road, rail, inland waterway or air.\n"
            "- Third-party bodily injury and death: unlimited, as required by law.\n"
            "- Third-party property damage: up to INR 7,50,000.\n"
            "- Personal accident cover for the owner-driver: INR 15,00,000."
        ),
        "limits": (
            "- Insured Declared Value (IDV): the current market value of the vehicle, set at purchase and shown on the schedule.\n"
            "- Compulsory deductible: INR 1,000 per own-damage claim for cars up to 1500 cc, INR 2,000 above 1500 cc.\n"
            "- Depreciation on parts replaced: 50% on rubber, plastic and nylon parts, 30% on fibreglass, 0-50% on metal parts by vehicle age.\n"
            "- Total loss: paid at IDV when repair cost exceeds 75% of the IDV."
        ),
        "add_ons": (
            "Optional covers for extra premium:\n"
            "- Zero Depreciation: no depreciation deducted on replaced parts (vehicles up to 5 years old).\n"
            "- Engine Protect: covers engine damage from water ingress and oil leakage.\n"
            "- Roadside Assistance: towing, flat tyre, battery jump-start and fuel delivery, 24x7.\n"
            "- Return to Invoice: pays the invoice price instead of the IDV on total loss or theft."
        ),
        "exclusions": (
            "Not covered:\n"
            "- Normal wear and tear, ageing and mechanical or electrical breakdown.\n"
            "- Damage while driving without a valid driving licence.\n"
            "- Damage while driving under the influence of alcohol or drugs.\n"
            "- Use of the vehicle outside its permitted use (for example as a taxi) or outside India.\n"
            "- Consequential loss, such as loss of income while the car is being repaired.\n"
            "- Tyres and tubes, unless damaged in the same accident as the vehicle."
        ),
        "waiting_periods": "No waiting period. Cover starts on the policy start date shown on the schedule, once the first installment is paid.",
        "claims": (
            "- Report the accident or theft within 24 hours using the support contact on your schedule.\n"
            "- For theft, injury to a third party or major damage, file a police report (FIR).\n"
            "- Do not repair the vehicle before our surveyor inspects it (usually within 48 hours).\n"
            "- Cashless repair is available at network garages; elsewhere pay and claim reimbursement.\n"
            "- An own-damage claim resets your No-Claim Bonus at the next renewal."
        ),
        "claim_documents": (
            "- Completed claim form.\n"
            "- Copy of the registration certificate (RC) and the driver's licence.\n"
            "- Police report (FIR) for theft, third-party injury or major accident.\n"
            "- Repair estimate and final invoice from the garage.\n"
            "- For theft: all original keys and the non-traceable report from the police."
        ),
        "renewal": (
            "Renew before the end date to keep continuous cover; a lapse requires a fresh vehicle inspection. "
            "No-Claim Bonus (NCB) on own-damage premium for each claim-free year: 20%, 25%, 35%, 45% and up to 50%. "
            "NCB belongs to you, not the car, and can be transferred to your next vehicle."
        ),
        "cancellation": (
            "You may cancel at any time; the own-damage premium is refunded on a short-period scale if no claim was made. "
            "Third-party cover cannot be cancelled while the vehicle is registered in your name unless you show proof of another valid policy."
        ),
        "grievance": _GRIEVANCE,
        "faq": (
            "- Q: Is a minor scratch worth claiming? A: Small claims may cost more in lost No-Claim Bonus than they pay; compare the repair cost with your NCB discount.\n"
            "- Q: Is my car covered if a friend drives it? A: Yes, if the driver holds a valid licence and is not under the influence.\n"
            "- Q: Is flood damage to the engine covered? A: Damage to the car from flood is covered; engine damage from driving through water needs the Engine Protect add-on.\n"
            "- Q: What happens if I sell the car? A: Transfer the policy to the new owner within 14 days, or cancel it and keep your NCB certificate."
        ),
        "glossary": (
            "- IDV (Insured Declared Value): the maximum we pay for total loss or theft.\n"
            "- Own damage: damage to your own vehicle.\n"
            "- Third-party liability: your legal liability for injury or damage you cause to others.\n"
            "- NCB (No-Claim Bonus): a discount on own-damage premium for claim-free years.\n"
            "- Deductible: the part of each own-damage claim that you pay yourself."
        ),
    },
    "LIFE": {
        "overview": (
            "Term Life Protect is a pure protection plan. It pays the sum insured to the nominee if the insured dies during the policy term. "
            "There is no maturity benefit and no surrender value."
        ),
        "coverage": (
            "- Death due to any cause, including illness and accident, during the policy term, subject to the exclusions.\n"
            "- The sum insured is paid as a lump sum to the nominee.\n"
            "- Terminal illness: if a doctor certifies a terminal illness with life expectancy under 12 months, 50% of the sum insured is paid in advance."
        ),
        "limits": (
            "- Sum insured: as shown on the policy schedule, fixed for the whole term.\n"
            "- Only one death benefit is paid; the policy ends after the claim is settled.\n"
            "- Smoking status, occupation and declared health conditions affect the premium; they must be disclosed truthfully."
        ),
        "add_ons": (
            "Optional riders for extra premium:\n"
            "- Accidental Death Benefit: pays an additional sum insured if death is due to an accident.\n"
            "- Critical Illness: pays a lump sum on diagnosis of a listed critical illness such as cancer, heart attack or stroke.\n"
            "- Waiver of Premium: future premiums are waived if the policyholder becomes totally and permanently disabled."
        ),
        "exclusions": (
            "- Suicide within 12 months of the policy start date: the nominee receives at least 80% of the premiums paid, as required by regulation.\n"
            "- Death due to participation in criminal acts.\n"
            "- Misrepresentation or non-disclosure of smoking status, occupation or health may lead to the claim being rejected "
            "within the first three years of the policy."
        ),
        "waiting_periods": (
            "No waiting period for accidental death. Death due to illness is covered from the policy start date once the first installment is paid. "
            "There is no waiting period on revival other than what is stated in the revival terms."
        ),
        "claims": (
            "- The nominee informs us of the death using the support contact, quoting the policy number.\n"
            "- We assign a claim manager who guides the nominee through the documents.\n"
            "- Claims are settled within 30 days of receiving all documents; if investigation is needed, it is completed within 90 days."
        ),
        "claim_documents": (
            "- Completed death claim form signed by the nominee.\n"
            "- Death certificate issued by the local authority.\n"
            "- Policy schedule (a copy is accepted).\n"
            "- Photo identity and address proof of the nominee, and a cancelled cheque.\n"
            "- For accidental or unnatural death: police report (FIR) and post-mortem report.\n"
            "- Medical records of the last illness, if death was due to illness."
        ),
        "renewal": (
            "Premiums are fixed for the whole term. A grace period of 30 days is allowed for each installment (15 days for monthly installments); "
            "cover continues during the grace period. If the premium is not paid by the end of the grace period the policy lapses, "
            "and can be revived within 5 years by paying the arrears and providing proof of good health."
        ),
        "cancellation": (
            "Free-look period: 30 days from receiving the policy, with a refund of premium less a proportionate risk premium for the days covered, "
            "stamp duty and medical test costs. After the free-look period the policy can be stopped at any time, but no surrender value is payable."
        ),
        "grievance": _GRIEVANCE,
        "faq": (
            "- Q: Who should be my nominee? A: Usually a spouse, child or parent. You can change the nominee at any time during the term.\n"
            "- Q: Do I get money back if I survive the term? A: No. Term Life Protect is pure protection with no maturity benefit.\n"
            "- Q: Does the policy cover death abroad? A: Yes, death anywhere in the world is covered.\n"
            "- Q: Are tax benefits available? A: Premiums may qualify under Section 80C and the death benefit under Section 10(10D); check with your tax adviser."
        ),
        "glossary": (
            "- Nominee: the person who receives the sum insured on the death of the insured.\n"
            "- Sum insured: the amount paid on death during the policy term.\n"
            "- Rider: an optional extra cover added to the base policy.\n"
            "- Grace period: extra time after the due date to pay the premium without losing cover.\n"
            "- Free-look period: the time to review the policy and cancel it for a refund."
        ),
    },
}

TERMS_TITLES = {
    "overview": "Overview",
    "coverage": "What is covered",
    "limits": "Limits and co-payments",
    "add_ons": "Optional add-on covers",
    "exclusions": "Exclusions",
    "waiting_periods": "Waiting periods",
    "claims": "How to claim",
    "claim_documents": "Documents needed for a claim",
    "renewal": "Renewal and grace period",
    "cancellation": "Cancellation & free-look",
    "grievance": "Complaints and grievance redressal",
    "faq": "Frequently asked questions",
    "glossary": "Key terms explained",
}


def terms_doc(product: str) -> tuple[str, list[dict]]:
    t = PRODUCT_TERMS[product]
    return f"Product Terms – {PRODUCT_NAMES[product]}", [_sec(sid, TERMS_TITLES[sid], t[sid]) for sid in SECTION_IDS["PRODUCT_TERMS"]]
