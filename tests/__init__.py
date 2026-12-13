"""IMPACTS protocol tests."""
from pathlib import Path
import tomllib

# Independent source expectation for the CLI, package and generated test workspaces.
with (Path(__file__).resolve().parents[1] / "pyproject.toml").open("rb") as source:
    VERSION = tomllib.load(source)["project"]["version"]
PIN = "v" + VERSION
