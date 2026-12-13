"""Kontrakt obrazu API (docker/README.md) sprawdzany bez uruchamiania Dockera."""

import re

import pytest


@pytest.fixture
def dockerfile(repo_root):
    return (repo_root / "docker" / "api.Dockerfile").read_text(encoding="utf-8")


@pytest.fixture
def dockerignore(repo_root):
    return (repo_root / ".dockerignore").read_text(encoding="utf-8").splitlines()


def test_dockerfile_does_not_use_conda(dockerfile):
    assert not re.search(r"conda|mamba", dockerfile, re.IGNORECASE)


def test_dockerfile_uses_port_from_env(dockerfile):
    cmd = next(line for line in dockerfile.splitlines() if line.startswith("CMD"))
    assert "$PORT" in cmd
    assert "--factory" in cmd


def test_dockerfile_installs_api_requirements_with_constraints(dockerfile):
    assert "pip install -r requirements/api.txt -c constraints.txt" in dockerfile


def test_dockerfile_has_no_secrets_or_database_address(dockerfile):
    assert "API_KEY" not in dockerfile
    assert "DATABASE_URL" not in dockerfile
    assert ".env" not in dockerfile


def test_dockerfile_runs_as_non_root(dockerfile):
    users = [line.split()[1] for line in dockerfile.splitlines() if line.startswith("USER ")]
    assert users and users[-1] != "root"


def test_dockerignore_allows_only_what_the_image_needs(dockerignore):
    assert dockerignore[0] == "*"
    allowed = {line[1:] for line in dockerignore if line.startswith("!")}
    assert ".env" not in allowed
    assert not any(
        path.startswith("data/") and "06_models/production" not in path for path in allowed
    )


def test_api_requirements_match_preflight_versions(repo_root):
    def pins(name):
        lines = (repo_root / "requirements" / name).read_text(encoding="utf-8").splitlines()
        return dict(
            line.split("==", 1)
            for line in (raw.strip() for raw in lines)
            if line and not line.startswith("#")
        )

    api = pins("api.txt")
    preflight = pins("preflight-s4.txt")
    for package in ("fastapi", "uvicorn", "sqlalchemy", "pydantic-settings"):
        assert api[package] == preflight[package], f"{package}: api.txt != preflight-s4.txt"
    assert "httpx" not in api
