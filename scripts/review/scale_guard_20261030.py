"""Fail-closed scale guard shared by correction builders and appliers."""
def scale_suspect(old_value, new_value, adjacent_values=()):
    if old_value not in (None, 0) and new_value is not None:
        ratio = abs(float(new_value) / float(old_value))
        if ratio >= 100 or ratio <= 0.01:
            return True
    if new_value not in (None, 0):
        for adjacent in adjacent_values:
            if adjacent in (None, 0):
                continue
            ratio = abs(float(new_value) / float(adjacent))
            if ratio >= 100 or ratio <= 0.01:
                return True
    return False
