"""Charge one full block for any started quarter-hour."""


def blocks(minutes: int) -> int:
    return (minutes + 14) // 15


def truncated(minutes: int) -> int:
    return minutes // 15
