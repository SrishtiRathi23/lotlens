"""Shared names and thresholds for the diagnosis engine (PRD sections 2 and 7)."""

STEP_QUESTIONS = {1: "Live?", 2: "Seen?", 3: "Clicked?", 4: "Reached out?", 5: "Closed?"}

# Step statuses (PRD 7.3). "weak" is shown as "Slow" for step 1.
OK, WEAK, FAILING, NOT_REACHED, INSUFFICIENT = "ok", "weak", "failing", "not_reached", "insufficient"

# Minimum data before a step is judged (PRD 7.3 table).
MIN_LIVE_DAYS = 7          # step 2
MIN_PEER_SRP = 200         # step 2: search views among peers
MIN_SRP = 200              # step 3
MIN_VDP = 80               # step 4
MIN_LEADS = 5              # step 5

FAIL_RATIO = 0.60          # ratio below this AND p < 0.05 -> failing
WEAK_RATIO = 0.80          # ratio below this -> weak
P_VALUE = 0.05
SLOW_FACTOR = 1.5          # step 1: time to live > 1.5 x peer median -> slow / failing

MIN_PEERS = 15             # fewer comparables -> "thin peer group" -> Not enough evidence

# 8-shot photo checklist (PRD 7.4), in the order a photographer usually shoots them.
CHECKLIST_ANGLES = [
    "front three-quarter",
    "rear three-quarter",
    "driver side profile",
    "front seats and dashboard",
    "odometer or instrument cluster",
    "rear seats",
    "cargo area",
    "wheel or tyre close-up",
]

PEER_QUALITY = {1: 1.0, 2: 0.8, 3: 0.6}

# Which evidence checks can point at which journey step (used for the "agreement" part of
# confidence, PRD 7.5). Step 5 has no listing evidence: lead handling is a people problem.
RELEVANT_CHECKS = {
    1: ["timing"],
    2: ["price_position"],
    3: ["photo_quality", "price_position"],
    4: ["photo_quality", "listing_completeness", "price_position"],
    5: [],
}

DEFAULT_HOLDING_COST_PER_DAY = 40
