from argparse import Namespace
from pathlib import Path

import pytest

from tools import deploy_release


ROOT = Path(__file__).resolve().parents[1]


def _args(**overrides):
    values = {
        "host": "nas.example.test",
        "user": "deploy",
        "port": 22,
        "identity": None,
        "remote_dir": "/volume1/docker/nogizaka-push",
        "tag": "sha-1234abc",
        "docker_bin": "/usr/local/bin/docker",
        "compose_file": "docker-compose.yml",
        "health_url": "http://127.0.0.1:46046/api/health/status",
        "attempts": 18,
        "interval": 5,
        "image_repo": "ghcr.io/tomisatonao/nogizaka-message-push",
    }
    values.update(overrides)
    return Namespace(**values)


def test_release_deployer_accepts_immutable_sha_and_version_tags():
    for tag in ("sha-1234abc", "sha-1234567890abcdef", "v1.2.3", "v1.2.3-rc.1"):
        command = deploy_release.build_ssh_command(_args(tag=tag))
        assert tag in command
        assert "BatchMode=yes" in command


def test_release_deployer_rejects_mutable_or_shell_unsafe_tags():
    for tag in ("latest", "main", "sha-123;reboot", "$(whoami)"):
        with pytest.raises(ValueError):
            deploy_release.build_ssh_command(_args(tag=tag))


def test_release_deployer_contains_health_check_and_rollback_without_passwords():
    source = (ROOT / "tools" / "deploy_release.py").read_text(encoding="utf-8")
    remote_script = deploy_release.REMOTE_DEPLOY_SCRIPT
    assert "rollback" in remote_script
    assert "${DOCKER_BIN}-compose" in remote_script
    assert "CURRENT_IMAGE_ID" in remote_script
    assert "RESTORED_IMAGE_ID" in remote_script
    assert r"grep -Eq '^(sha-[0-9a-f]{7,40}|v[0-9]+\.[0-9]+\.[0-9]+" in remote_script
    assert "unsupported Compose interpolation variables" in remote_script
    assert "COMPOSE_BACKUP=.deploy-compose.previous" in remote_script
    assert "unset APP_IMAGE_TAG WEB_ADMIN_BIND NAPCAT_EVENT_BIND" in remote_script
    assert "sed -i.bak" not in remote_script
    assert 'cp "$ENV_FILE"' not in remote_script
    assert "/api/health/status" in source
    assert "NAS_PASS" not in source
    assert "password=" not in source


def test_compose_files_support_pinned_release_tag():
    for name in ("docker-compose.yml", "docker-compose.with-napcat.yml"):
        compose = (ROOT / name).read_text(encoding="utf-8")
        assert "${APP_IMAGE_TAG:-latest}" in compose


def test_image_publish_is_gated_by_test_job_and_emits_sha_tag():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "needs: [lint-typecheck, test, browser-tests, frontend]" in workflow
    assert "type=sha,format=short,prefix=sha-" in workflow
    assert "APP_GIT_SHA=${{ github.sha }}" in workflow
    assert not (ROOT / ".github" / "workflows" / "docker-publish.yml").exists()


def test_container_build_exposes_release_metadata_to_health_endpoint():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "ARG APP_VERSION=dev" in dockerfile
    assert "APP_VERSION=${APP_VERSION}" in dockerfile
    assert "APP_GIT_SHA=${APP_GIT_SHA}" in dockerfile
    assert "APP_BUILD_TIME=${APP_BUILD_TIME}" in dockerfile


@pytest.mark.parametrize("current,target,stored,allowed,expected", [
    (1, 1, None, True, "1"),
    (1, 0, None, False, None),
    (0, 0, "1", False, "1"),
    (0, 1, "1", True, "1"),
    (2, 3, "1", True, "2"),
    (1, 1, "invalid", False, "invalid"),
    (1, 1, "", False, ""),
])
def test_persistent_reader_floor_executes_in_shell(tmp_path, current, target, stored, allowed, expected):
    import os
    import shutil
    import subprocess

    bash = shutil.which("sh")
    if not bash:
        pytest.skip("A POSIX shell is required for deployment script execution")
    floor_path = tmp_path / ".deploy-delivery-reader-floor"
    if stored is not None:
        floor_path.write_text(stored, encoding="utf-8")
    script = deploy_release.REMOTE_DEPLOY_SCRIPT
    functions = script[script.index("reader_epoch() {"):script.index("if ! check_delivery_reader_floor;")]
    stub = """
set -u
fake_docker() {
  for value in "$@"; do last=$value; done
  case "$last" in current) echo "$CURRENT_EPOCH" ;; *) echo "$TARGET_EPOCH" ;; esac
}
DOCKER_BIN=fake_docker
CURRENT_IMAGE_ID=current
IMAGE_REPO=image
TARGET_TAG=target
"""
    result = subprocess.run([bash, "-c",
                             stub + functions + "\ncheck_delivery_reader_floor"],
                            cwd=tmp_path, env={**os.environ, "CURRENT_EPOCH": str(current),
                                               "TARGET_EPOCH": str(target)},
                            capture_output=True, text=True, timeout=15)
    assert (result.returncode == 0) is allowed, result.stderr
    actual = floor_path.read_text(encoding="utf-8").strip() if floor_path.exists() else None
    assert actual == expected


def test_dockerfile_uses_tini_as_pid1_reaper():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "tini" in dockerfile
    assert 'ENTRYPOINT ["/usr/bin/tini", "--", "./entrypoint.sh"]' in dockerfile
