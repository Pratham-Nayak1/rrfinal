"""Clean ordinary control flow."""

def describe(value: int) -> str:
    if value > 0:
        return "positive"
    if value < 0:
        return "negative"
    return "zero"

