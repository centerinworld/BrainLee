"""Common fail-closed CLI guard for manual database writers."""


def require_approval(apply: bool, approval_ref: str | None) -> str | None:
    ref = (approval_ref or "").strip() or None
    if apply and not ref:
        raise SystemExit("--apply requires --approval-ref")
    return ref
