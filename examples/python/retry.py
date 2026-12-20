"""These functions take whole minutes and return a cache membership decision."""


def present(delay: int, ttl: int) -> bool:
    return delay < ttl


def off_by_one(delay: int, ttl: int) -> bool:
    return delay <= ttl


def remaining(delay: int, ttl: int) -> bool:
    minutes = ttl - delay
    if minutes >= 1:
        return True
    return False
