"""Names of gold/label fields, for the guards that keep them away from verifiers.

Kept here, next to the gold data code, because CI greps src/verifiers and src/generation
for these names: a verifier must not mention them, even to block them. Guards import this
list instead (src/verifiers/check_result.py ensure_no_gold).

Rule (issue template): verifiers and generators never see gold_*, gold_verdict, error_types.
"""

LABEL_PREFIXES = ("gold",)
LABEL_FIELDS = frozenset({"error_types"})
