from datetime import timedelta

from app.schedules.enums import PowerState

SLOTS_PER_DAY = 48
SLOT_MINUTES = 30
SLOT = timedelta(minutes=SLOT_MINUTES)
# «1.1» (підчерга) або «1» (група без підчерг, як їх називає оператор у Чернівцях).
QUEUE_PATTERN = r"^[1-9]\d?(\.\d)?$"
SLOTS_PATTERN = rf"^[012]{{{SLOTS_PER_DAY}}}$"

UNKNOWN_DAY = str(PowerState.UNKNOWN.value) * SLOTS_PER_DAY
ON_DAY = str(PowerState.ON.value) * SLOTS_PER_DAY

# Підчерги 1.1 ... 6.2, на які ділять області з дванадцятьма чергами.
QUEUES = tuple(f"{group}.{sub}" for group in range(1, 7) for sub in (1, 2))

# У Києві, найбільшому, 60 черг.
MAX_QUEUES = 64

# Скільки останніх знімків пари (джерело, область) лишається. Клієнтам повертається лише
# найновіший, решта потрібна для розбору збоїв, тож історія не росте безмежно.
SNAPSHOTS_KEPT = 50
