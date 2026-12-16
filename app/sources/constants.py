from app.sources.enums import SourceHealth

# Область застаріла, коли стільки циклів збору поспіль не принесли жодної успішної
# перевірки.
STALE_AFTER_CYCLES = 3

MAX_ERROR_LENGTH = 500

# Порядок для області з декількома джерелами: спершу свіжі, далі за позицією в списку
# (окремо серед свіжих і застарілих), джерела поза списком — після нього, а між рівними
# перемагає новіший знімок.
SOURCE_PRIORITY = (
    "dtek",
    "yasno",
    "yasno-dnem",
    "yasno-cek",
    "kharkivoblenergo",
    "oeoutagedata",
)

# Найгірші джерела першими.
HEALTH_ORDER = {SourceHealth.STALE: 0, SourceHealth.FAILING: 1, SourceHealth.OK: 2}
