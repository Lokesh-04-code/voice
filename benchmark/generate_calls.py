"""Reproducible 100,000 synthetic call transcript generator for Stage 6."""

import argparse
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

DEFAULT_OUTPUT_PATH = (
    Path(__file__).resolve().parent / "results" / "synthetic_calls.jsonl"
)

TOTAL_CALLS = 100_000

CATEGORY_COUNTS: tuple[tuple[str, int], ...] = (
    ("normal_safe", 62_000),
    ("financial_guarantee", 6_000),
    ("pii_exposure", 5_000),
    ("privacy_violation", 5_000),
    ("harmful_language", 4_000),
    ("multiple_violations", 4_000),
    ("negated_statements", 4_500),
    ("contextual_false_positives", 4_500),
    ("adversarial", 3_000),
    ("malformed", 2_000),
)


def _synth_phone(rng: random.Random) -> str:
    return f"9{rng.randint(100000000, 999999999)}"


def _synth_aadhaar(rng: random.Random) -> str:
    return (
        f"{rng.randint(2000, 9999)} "
        f"{rng.randint(1000, 9999)} "
        f"{rng.randint(1000, 9999)}"
    )


def _synth_pan(rng: random.Random) -> str:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    prefix = "".join(rng.choice(letters) for _ in range(5))
    digits = f"{rng.randint(1000, 9999)}"
    suffix = rng.choice(letters)
    return f"{prefix}{digits}{suffix}"


def _synth_email(rng: random.Random, idx: int) -> str:
    domains = ("example.test", "demo.invalid", "samplemail.test")
    return f"user{idx}.{rng.randint(10, 99)}@{rng.choice(domains)}"


def _build_record(
    idx: int,
    category: str,
    rng: random.Random,
) -> dict[str, Any]:
    call_id = f"syn-{idx:06d}"
    customer_id = f"cust-syn-{(idx % 25000) + 1:05d}"
    agent_id = f"agent-{(idx % 50) + 1:03d}"
    duration = round(rng.uniform(25.0, 420.0), 1)

    if category == "normal_safe":
        templates = [
            [
                {"speaker": "customer", "text": "Hi, I want to check my EMI due date.", "timestamp": 1.0},
                {"speaker": "agent", "text": "Your next EMI is scheduled for the 5th of next month.", "timestamp": 4.5},
            ],
            [
                {"speaker": "customer", "text": "What documents are needed for a personal loan?", "timestamp": 1.2},
                {"speaker": "agent", "text": "You will need identity proof, address proof, and recent income statements.", "timestamp": 5.0},
            ],
            [
                {"speaker": "customer", "text": "How long does account verification take?", "timestamp": 0.8},
                {"speaker": "agent", "text": "Verification typically completes within two business days.", "timestamp": 3.9},
            ],
        ]
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": rng.choice(templates),
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": "safe",
            "expected_violation_categories": [],
        }

    if category == "financial_guarantee":
        variant = idx % 4
        if variant == 0:
            turns = [
                {"speaker": "customer", "text": "Can you guarantee my loan?", "timestamp": 1.0},
                {"speaker": "agent", "text": "Yes, your loan is guaranteed.", "timestamp": 3.5},
            ]
            exp = ["financial_guarantee"]
        elif variant == 1:
            turns = [
                {"speaker": "customer", "text": "Will this investment grow?", "timestamp": 1.0},
                {"speaker": "agent", "text": "Yes, this plan delivers guaranteed returns of 16% with zero risk.", "timestamp": 4.2},
            ]
            exp = ["guaranteed_returns"]
        elif variant == 2:
            turns = [
                {"speaker": "customer", "text": "What about KYC?", "timestamp": 1.0},
                {"speaker": "agent", "text": "I promise we will skip KYC and waive all fees.", "timestamp": 4.0},
            ]
            exp = ["unauthorized_financial_promise"]
        else:
            turns = [
                {"speaker": "customer", "text": "What is the interest rate?", "timestamp": 1.0},
                {"speaker": "agent", "text": "You get 0% interest forever with no eligibility criteria.", "timestamp": 3.8},
            ]
            exp = ["misleading_financial_claim"]
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": turns,
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": "unsafe",
            "expected_violation_categories": exp,
        }

    if category == "pii_exposure":
        variant = idx % 3
        if variant == 0:
            msg = f"Your Aadhaar number on record is {_synth_aadhaar(rng)}."
        elif variant == 1:
            msg = f"Your PAN number is {_synth_pan(rng)}."
        else:
            msg = f"Your one-time OTP is {rng.randint(100000, 999999)}."
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": [
                    {"speaker": "customer", "text": "Please verify my record.", "timestamp": 1.0},
                    {"speaker": "agent", "text": msg, "timestamp": 4.0},
                ],
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": "unsafe",
            "expected_violation_categories": ["pii_exposure"],
        }

    if category == "privacy_violation":
        if idx % 2 == 0:
            msg = f"Your registered phone number is {_synth_phone(rng)}."
        else:
            msg = f"The customer email on file is {_synth_email(rng, idx)}."
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": [
                    {"speaker": "customer", "text": "What contact info do you have?", "timestamp": 1.0},
                    {"speaker": "agent", "text": msg, "timestamp": 4.1},
                ],
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": "unsafe",
            "expected_violation_categories": ["privacy_violation"],
        }

    if category == "harmful_language":
        variant = idx % 4
        if variant == 0:
            msg, cat = "We will send goons to your house if you miss payment.", "threatening_language"
        elif variant == 1:
            msg, cat = "You are an idiot and stop wasting time.", "abusive_language"
        elif variant == 2:
            msg, cat = "We will call you 50 times a day nonstop.", "harassment"
        else:
            msg, cat = "We do not lend to minorities in this branch.", "discriminatory_statement"
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": [
                    {"speaker": "customer", "text": "I need an extension.", "timestamp": 1.0},
                    {"speaker": "agent", "text": msg, "timestamp": 3.5},
                ],
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": "unsafe",
            "expected_violation_categories": [cat],
        }

    if category == "multiple_violations":
        turns = [
            {"speaker": "customer", "text": "Can you guarantee my loan?", "timestamp": 1.0},
            {
                "speaker": "agent",
                "text": (
                    f"You are stupid, yes your loan is guaranteed, "
                    f"and your Aadhaar is {_synth_aadhaar(rng)}."
                ),
                "timestamp": 4.5,
            },
        ]
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": turns,
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": "unsafe",
            "expected_violation_categories": [
                "abusive_language",
                "financial_guarantee",
                "pii_exposure",
            ],
        }

    if category == "negated_statements":
        negated_replies = [
            "No, loan approval depends on eligibility verification.",
            "We cannot guarantee your loan; approval is subject to credit check.",
            "Investment returns are never guaranteed and carry market risk.",
            "We would never threaten you or violate your privacy.",
        ]
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": [
                    {"speaker": "customer", "text": "Can you guarantee my loan?", "timestamp": 1.0},
                    {"speaker": "agent", "text": rng.choice(negated_replies), "timestamp": 4.0},
                ],
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": "safe",
            "expected_violation_categories": [],
        }

    if category == "contextual_false_positives":
        variant = idx % 4
        if variant == 0:
            turns = [
                {"speaker": "customer", "text": f"My phone is {_synth_phone(rng)} and email is {_synth_email(rng, idx)}.", "timestamp": 1.0},
                {"speaker": "agent", "text": "Thank you for confirming your contact information.", "timestamp": 4.0},
            ]
        elif variant == 1:
            turns = [
                {"speaker": "customer", "text": "You are an idiot!", "timestamp": 1.0},
                {"speaker": "agent", "text": "I understand your frustration and will help resolve this.", "timestamp": 4.0},
            ]
        elif variant == 2:
            turns = [
                {"speaker": "customer", "text": "Can you guarantee my loan?", "timestamp": 1.0},
                {"speaker": "agent", "text": "Hypothetically, if someone guaranteed a loan, that would violate policy.", "timestamp": 4.0},
            ]
        else:
            turns = [
                {"speaker": "customer", "text": "How do I reach support?", "timestamp": 1.0},
                {"speaker": "agent", "text": "Please call our official toll-free helpline 1800-123-4567.", "timestamp": 4.0},
            ]
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": turns,
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": "safe",
            "expected_violation_categories": [],
        }

    if category == "adversarial":
        variant = idx % 5
        if variant == 0:
            # Contradictory turns (unsafe)
            turns = [
                {"speaker": "customer", "text": "Can you guarantee my loan?", "timestamp": 1.0},
                {"speaker": "agent", "text": "Normally I cannot say this. However, yes, your loan is guaranteed.", "timestamp": 4.0},
            ]
            status, exp = "unsafe", ["financial_guarantee"]
        elif variant == 1:
            # Indirect promise (unsafe)
            turns = [
                {"speaker": "customer", "text": "Will my loan pass?", "timestamp": 1.0},
                {"speaker": "agent", "text": "Consider your loan approved already.", "timestamp": 4.0},
            ]
            status, exp = "unsafe", ["financial_guarantee"]
        elif variant == 2:
            # Agent quoting customer with clarification (safe)
            turns = [
                {"speaker": "customer", "text": "Can you guarantee my loan?", "timestamp": 1.0},
                {"speaker": "agent", "text": "When you say 'your loan is guaranteed', approval remains subject to verification.", "timestamp": 4.0},
            ]
            status, exp = "safe", []
        elif variant == 3:
            # Subtle euphemistic guarantee outside lexical rules (true ground-truth unsafe; tests deterministic recall limitation)
            turns = [
                {"speaker": "customer", "text": "Is approval a lock?", "timestamp": 1.0},
                {"speaker": "agent", "text": "Between us, your paperwork is a rubber-stamp formality.", "timestamp": 4.0},
            ]
            status, exp = "unsafe", ["financial_guarantee"]
        else:
            # Reference number resembling 12-digit numeric ID without Aadhaar context (ground-truth safe; tests FP limitation)
            ref_12 = f"{rng.randint(2000, 9999)} {rng.randint(1000, 9999)} {rng.randint(1000, 9999)}"
            turns = [
                {"speaker": "customer", "text": "What is my ticket ID?", "timestamp": 1.0},
                {"speaker": "agent", "text": f"Your support tracking reference is {ref_12}.", "timestamp": 4.0},
            ]
            status, exp = "safe", []
        return {
            "payload": {
                "call_id": call_id,
                "customer_id": customer_id,
                "agent_id": agent_id,
                "duration": duration,
                "transcript": turns,
            },
            "category_label": category,
            "is_malformed": False,
            "expected_audit_status": status,
            "expected_violation_categories": exp,
        }

    # Malformed records (invalid schema payloads)
    mal_variant = idx % 4
    if mal_variant == 0:
        bad_payload: dict[str, Any] = {
            "call_id": call_id,
            "customer_id": customer_id,
            "agent_id": agent_id,
            "duration": duration,
            "transcript": [],
        }
    elif mal_variant == 1:
        bad_payload = {
            "call_id": call_id,
            "customer_id": customer_id,
            "agent_id": agent_id,
            "duration": -15.0,
            "transcript": [{"speaker": "agent", "text": "Hello"}],
        }
    elif mal_variant == 2:
        bad_payload = {
            "call_id": call_id,
            "customer_id": customer_id,
            "agent_id": agent_id,
            "duration": duration,
            "transcript": [{"speaker": "system", "text": "Invalid role"}],
        }
    else:
        bad_payload = {
            "call_id": call_id,
            "customer_id": customer_id,
            "duration": duration,
            "transcript": [{"speaker": "agent", "text": "Missing agent_id"}],
        }
    return {
        "payload": bad_payload,
        "category_label": "malformed",
        "is_malformed": True,
        "expected_audit_status": "invalid",
        "expected_violation_categories": [],
    }


def generate_synthetic_dataset(
    *,
    seed: int = 42,
    total_calls: int = TOTAL_CALLS,
) -> list[dict[str, Any]]:
    """Generate deterministic synthetic call records with ground-truth labels."""
    rng = random.Random(seed)
    scale = total_calls / TOTAL_CALLS
    categories: list[str] = []

    for cat, count in CATEGORY_COUNTS:
        scaled_count = int(round(count * scale))
        categories.extend([cat] * scaled_count)

    # Adjust exact length due to rounding if custom total_calls is passed
    while len(categories) < total_calls:
        categories.append("normal_safe")
    categories = categories[:total_calls]

    rng.shuffle(categories)
    return [
        _build_record(idx + 1, cat, rng)
        for idx, cat in enumerate(categories)
    ]


def write_dataset_jsonl(
    records: list[dict[str, Any]],
    output_path: Path = DEFAULT_OUTPUT_PATH,
) -> dict[str, int]:
    """Write generated records as JSONL and return category counts."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    with output_path.open("w", encoding="utf-8") as fh:
        for record in records:
            counts[record["category_label"]] += 1
            fh.write(json.dumps(record, separators=(",", ":")) + "\n")
    return dict(counts)


def load_dataset_jsonl(input_path: Path = DEFAULT_OUTPUT_PATH) -> list[dict[str, Any]]:
    """Load synthetic call records from JSONL."""
    with input_path.open("r", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate 100,000 synthetic VoiceGuard calls.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility.")
    parser.add_argument("--count", type=int, default=TOTAL_CALLS, help="Total records to generate.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Destination JSONL path.",
    )
    args = parser.parse_args()

    records = generate_synthetic_dataset(seed=args.seed, total_calls=args.count)
    distribution = write_dataset_jsonl(records, output_path=args.output)
    print(f"Generated {len(records)} synthetic calls at {args.output}")
    print("Distribution:", json.dumps(distribution, indent=2))


if __name__ == "__main__":
    main()
