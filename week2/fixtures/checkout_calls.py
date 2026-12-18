"""Synthetic checkout source for the read-only chat preview. Both APIs use milliseconds."""


def authorize_order(gateway, order):
    return gateway.authorize(order, timeout_ms=40)


def cache_quote(cache, key, quote):
    cache.set(key, quote, ttl_ms=40)
