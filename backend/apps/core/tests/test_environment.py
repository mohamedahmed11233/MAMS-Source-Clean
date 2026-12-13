import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location(
    "mams_setup_env", ROOT / "infrastructure/setup_env.py"
)
setup_env = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup_env)


def test_local_secrets_generated_independently(tmp_path):
    (tmp_path / ".env.example").write_text((ROOT / ".env.example").read_text())
    setup_env.create_environment(tmp_path)
    values = dict(
        line.split("=", 1)
        for line in (tmp_path / ".env").read_text().splitlines()
        if line and not line.startswith("#")
    )
    secrets = [values[key] for key in ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "REDIS_PASSWORD")]
    assert all(len(value) >= 48 for value in secrets)
    assert len(set(secrets)) == 3


def test_existing_configuration_never_overwritten(tmp_path):
    target = tmp_path / ".env"
    target.write_text("original private configuration")
    with pytest.raises(FileExistsError):
        setup_env.create_environment(tmp_path)
    assert target.read_text() == "original private configuration"
