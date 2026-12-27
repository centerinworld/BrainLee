"""Conservative report-basis policy used by config writers."""


def holding_company_preferred_report_type(*, cfs_confirmed: bool,
                                          separate_only_confirmed: bool) -> str | None:
    """Return OFS only for an explicitly confirmed separate-only filer.

    A holding-company label, a prior fetch failure, or an absent CFS row is
    insufficient evidence and returns None.
    """
    if cfs_confirmed:
        return "CFS"
    if separate_only_confirmed:
        return "OFS"
    return None
