from dataclasses import dataclass


@dataclass(frozen=True)
class Shift:
    code: str
    label: str
    start: int
    end: int


SHIFTS = {
    "A": Shift("A", "Morning", 6, 14),
    "B": Shift("B", "Afternoon", 14, 22),
    "C": Shift("C", "Night", 22, 30),
}


@dataclass(frozen=True)
class TaskSchedule:
    name: str
    category: str
    times_by_shift: dict[str, tuple[str, ...]]
    status: str = "configured"


SCHEDULES = (
    TaskSchedule("Sender Domain", "Alert", {
        "A": ("06:00", "08:00", "10:00", "12:00"),
        "B": ("14:00", "16:00", "18:00", "20:00"),
        "C": ("22:00", "00:00", "02:00", "04:00"),
    }),
    TaskSchedule("OLC Google Spam", "Alert", {
        "A": ("06:00", "09:00", "12:00"),
        "B": ("15:00", "18:00", "21:00"),
        "C": ("00:00", "03:00"),
    }),
    TaskSchedule("Abused TLD", "Alert", {
        "A": ("06:00", "09:00", "12:00"),
        "B": ("15:00", "18:00", "21:00"),
        "C": ("00:00", "03:00"),
    }),
    TaskSchedule("FN Outlier", "Alert", {
        "A": tuple(f"{h:02d}:00" for h in range(6, 14)),
        "B": tuple(f"{h:02d}:00" for h in range(14, 22)),
        "C": tuple([f"{h:02d}:00" for h in range(22, 24)] + [f"{h:02d}:00" for h in range(0, 6)]),
    }),
    TaskSchedule("FN Outlier Sender Prevalence", "Alert", {
        "A": tuple(f"{h:02d}:30" for h in range(6, 14)),
        "B": tuple(f"{h:02d}:30" for h in range(14, 22)),
        "C": tuple([f"{h:02d}:30" for h in range(22, 24)] + [f"{h:02d}:30" for h in range(0, 6)]),
    }),
    TaskSchedule("Aggressive FP", "Alert", {"A": ("08:00",), "B": ("16:00",), "C": ("00:00",)}),
    TaskSchedule("Clustering by TDNA", "Alert", {
        "A": ("06:00", "09:00", "12:00"),
        "B": ("15:00", "18:00", "21:00"),
        "C": ("00:00", "03:00"),
    }),
)

MANUAL_TASKS = (
    "Manual FN VA 60", "FP Domain List", "Simple Subject", "DKIM Reply",
    "Consumer WG FP", "ML Model FP", "FP URL List", "SEWR TDNA Outbound",
    "FP by From Sender", "Spam from Amazon", "Clustering by Subject",
)


def schedule_for_shift(shift_code: str) -> list[dict]:
    """Return concrete execution slots and explicit unresolved schedules."""
    result = []
    for task in SCHEDULES:
        if task.status != "configured":
            result.append({"task": task.name, "category": task.category, "status": task.status, "times": []})
        else:
            result.append({"task": task.name, "category": task.category, "status": "configured", "times": list(task.times_by_shift[shift_code])})
    return result
