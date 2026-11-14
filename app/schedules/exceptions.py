from collections.abc import Iterable


class ScheduleNotFoundError(Exception):
    """Запитаної області, доби чи черги немає в графіку; повідомлення називає, чого
    саме.
    """


class RegionNotFoundError(ScheduleNotFoundError):
    def __init__(self, regions: Iterable[str]) -> None:
        super().__init__(f"No schedule for region: {', '.join(regions)}.")


class RegionDaysNotFoundError(ScheduleNotFoundError):
    def __init__(self, regions: Iterable[str]) -> None:
        super().__init__(f"No schedule for today or tomorrow in: {', '.join(regions)}.")


class NoSchedulesYetError(ScheduleNotFoundError):
    def __init__(self) -> None:
        super().__init__("No schedules available yet")


class NoDaysError(ScheduleNotFoundError):
    def __init__(self) -> None:
        super().__init__("No schedule for today or tomorrow.")


class QueueNotFoundError(ScheduleNotFoundError):
    def __init__(self, queues: Iterable[str]) -> None:
        super().__init__(f"Queue not found: {', '.join(queues)}")
