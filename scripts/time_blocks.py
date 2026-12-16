"""Appointment start-time groups shared by the clinic dashboard."""

BLOCK_HOURS = (
    (9, 12, "Morning"),
    (13, 16, "Afternoon"),
    (16, 19, "Late afternoon"),
    (19, 22, "Evening"),
)
TIME_BLOCKS = tuple(label for _, _, label in BLOCK_HOURS)


def get_time_block(start_time):
    """Map a datetime or pandas Timestamp to its block. End hours are exclusive."""
    for start, end, label in BLOCK_HOURS:
        if start <= start_time.hour < end:
            return label
    raise ValueError(f"Appointment outside clinic hours: {start_time}")
