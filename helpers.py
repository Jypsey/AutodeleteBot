import re


def time_formatter(time_input: str) -> int | None:
    match = re.fullmatch(r"\s*(\d+)\s*([hms])\s*", time_input.lower())
    if match is None:
        return None

    amount = int(match.group(1))
    unit = match.group(2)
    multipliers = {"h": 3600, "m": 60, "s": 1}
    return amount * multipliers[unit]
