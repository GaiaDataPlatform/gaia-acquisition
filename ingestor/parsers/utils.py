"""Shared NMEA utility functions used across parser modules."""


def validate_checksum(sentence: str) -> bool:
    """
    Validate the NMEA 0183 XOR checksum.

    Checksum is the XOR of all bytes between '$' (exclusive) and '*' (exclusive).
    Returns True if the checksum is valid or if the sentence has no checksum field.
    """
    if "*" not in sentence:
        return True  # No checksum present — accept as-is

    try:
        body, chk_str = sentence.rsplit("*", 1)
        expected = int(chk_str[:2], 16)
        # XOR of all chars between $ and *
        actual = 0
        for ch in body.lstrip("$!"):
            actual ^= ord(ch)
        return actual == expected
    except (ValueError, IndexError):
        return False


def nmea_lat(value: str, hemi: str) -> float | None:
    """
    Convert NMEA latitude string (ddmm.mmmm) + hemisphere to decimal degrees.
    Returns None on invalid input.
    """
    if not value or not hemi:
        return None
    try:
        deg = float(value[:2])
        mins = float(value[2:])
        dd = deg + mins / 60.0
        if hemi.upper() == "S":
            dd = -dd
        return round(dd, 8)
    except (ValueError, IndexError):
        return None


def nmea_lon(value: str, hemi: str) -> float | None:
    """
    Convert NMEA longitude string (dddmm.mmmm) + hemisphere to decimal degrees.
    Returns None on invalid input.
    """
    if not value or not hemi:
        return None
    try:
        deg = float(value[:3])
        mins = float(value[3:])
        dd = deg + mins / 60.0
        if hemi.upper() == "W":
            dd = -dd
        return round(dd, 8)
    except (ValueError, IndexError):
        return None


def safe_float(value: str) -> float | None:
    """Parse float, return None on empty string or conversion error."""
    try:
        return float(value) if value.strip() else None
    except (ValueError, AttributeError):
        return None


def safe_int(value: str) -> int | None:
    """Parse int, return None on empty string or conversion error."""
    try:
        return int(value) if value.strip() else None
    except (ValueError, AttributeError):
        return None
