"""Synthetic checkout source for the read-only chat preview. Both APIs use milliseconds."""


def authorize_order(gateway, order):
    return gateway.authorize(order, timeout_ms=400_000)


def cache_quote(cache, key, quote):
    cache.set(key, quote, ttl_ms=400_000)
