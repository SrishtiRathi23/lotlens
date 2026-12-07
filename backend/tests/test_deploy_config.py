"""The Vercel config (pyproject.toml, vercel.json) must stay in step with the app."""
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _requirements() -> list[str]:
    lines = (ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]


def test_vercel_dependencies_match_backend_requirements():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert sorted(project["dependencies"]) == sorted(_requirements())


def test_vercel_entrypoint_and_function_config_point_at_the_app():
    vercel = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["vercel"]
    module, attr = vercel["entrypoint"].split(":")
    assert (ROOT / (module.replace(".", "/") + ".py")).is_file() and attr == "app"
    functions = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))["functions"]
    assert list(functions) == [module.replace(".", "/") + ".py"]
