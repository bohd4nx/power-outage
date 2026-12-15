from enum import StrEnum


class NoticeSort(StrEnum):
    """Порядок списку оголошень.

    - `severity`: найтерміновіші першими, далі за областю.
    - `region`: за slug області, далі найтерміновіші.
    - `since`: найновіші першими.
    """

    SEVERITY = "severity"
    REGION = "region"
    SINCE = "since"


class NoticeKind(StrEnum):
    """Про що загальнообласне оголошення, найтерміновіші першими.

    - `emergency`: раптові відключення за рішенням Укренерго, без графіка.
    - `accident`: відключення через відмову обладнання.
    - `network_limits`: мережеві обмеження: відключення поза графіком там, де
      мережа не витримує навантаження.
    - `planned_works`: відключення для обслуговування чи ремонту.
    - `scheduled`: стабілізаційні відключення за опублікованим графіком.
    - `other`: оголошення, що не належить до жодного з перелічених видів.
    """

    EMERGENCY = "emergency"
    ACCIDENT = "accident"
    NETWORK_LIMITS = "network_limits"
    PLANNED_WORKS = "planned_works"
    SCHEDULED = "scheduled"
    OTHER = "other"
