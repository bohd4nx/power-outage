from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def load_fixture(name: str) -> str:
    """Збережена сторінка чи відповідь джерела з `tests/fixtures`."""
    return (FIXTURES / name).read_text(encoding="utf-8")
