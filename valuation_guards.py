"""Guards for displaying valuation ratios."""


def guard_per(per, eps=None):
    """Return PER only when the ratio and (when available) EPS are positive."""
    if per is None or per <= 0:
        return None
    if eps is not None and eps <= 0:
        return None
    return per


def guard_pbr(pbr, bps=None):
    """Return PBR only when the ratio and (when available) BPS are positive."""
    if pbr is None or pbr <= 0:
        return None
    if bps is not None and bps <= 0:
        return None
    return pbr
