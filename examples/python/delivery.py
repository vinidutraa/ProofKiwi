"""Offer free delivery starting at 5,000 cents, after discounts."""


def net(subtotal: int, discount: int) -> int:
    if discount >= subtotal:
        return 0
    return subtotal - discount


def qualifies(amount: int) -> bool:
    return amount >= 5000


def free_delivery(subtotal: int, discount: int) -> bool:
    return qualifies(net(subtotal, discount))
