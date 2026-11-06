from app.core.constants import ROOT


def test_root_is_the_project_directory() -> None:
    assert (ROOT / "pyproject.toml").is_file()
    assert (ROOT / "app" / "core" / "logging.json").is_file()
