import re

# Order matters: specific patterns first.
PATTERNS = [
    (re.compile(r"(?i)(\b(?:old |new |current )?(?:password|passwd|pwd)\s*(?:was|is|=|:)\s*)([^\s,;]+)"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(\b(?:otp|one[- ]time (?:code|password)|verification code)\s*(?:was|is|=|:)?\s*)(\d{4,8})\b"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(\b(?:token|api[_-]?key|secret|bearer)\s*(?:was|is|=|:)?\s*)([A-Za-z0-9._\-]{8,})"), r"\1[REDACTED]"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"), "[REDACTED]"),
]

def mask_secrets(text):
    for pattern, repl in PATTERNS:
        text = pattern.sub(repl, text)
    return text

def contains_secret(text):
    return mask_secrets(text) != text

if __name__ == "__main__":
    tests = [
        "I'm locked out. My employee ID is E1234 and my old password was Summer@2026, please reset it.",
        "my otp is 482913",
        "token=abcd1234efgh5678",
        "key sk-abcdefghij1234567890",
        "VPN keeps dropping",
    ]
    for t in tests:
        print(t, "\n  ->", mask_secrets(t))
    assert "Summer@2026" not in mask_secrets(tests[0])
    assert "482913" not in mask_secrets(tests[1])
    assert "abcd1234efgh5678" not in mask_secrets(tests[2])
    assert mask_secrets(tests[4]) == tests[4]
    print("safety.py OK")
