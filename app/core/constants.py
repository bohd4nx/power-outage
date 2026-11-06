from pathlib import Path

# Усі файли, які читає застосунок, адресуються звідси, а не від робочого каталогу.
ROOT = Path(__file__).resolve().parents[2]

LOGGING_CONFIG = ROOT / "app" / "core" / "logging.json"
