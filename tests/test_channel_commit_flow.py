from pathlib import Path

import pytest

from src import webui
from src.webui_modules import config_service


def _base_config() -> dict:
    return {
        "accounts": {"nogi": {"group": "nogizaka", "auth": "web"}},
        "monitor": [{"id": "1", "name": "冨里 奈央", "account": "nogi", "groups": []}],
        "qq_official_bots": [
            {"name": "bot_a", "app_id": "102001", "target_openid": "OPENID_A"},
            {"name": "bot_b", "app_id": "102001", "group_openid": "GROUP_B"},
        ],
    }


def test_validate_secret_commit_operations_secret_copies_rules() -> None:
    cfg = _base_config()
    _, _, _, _, copies, errors = webui._validate_secret_commit_operations(
        {
            "config": cfg,
            "secret_copies": [{"from": "BOT_A_CLIENT_SECRET", "to": "BOT_B_CLIENT_SECRET"}],
        }
    )
    assert errors == []
    assert copies == [{"from": "BOT_A_CLIENT_SECRET", "to": "BOT_B_CLIENT_SECRET"}]

    # Invalid key rejected
    _, _, _, _, _, bad_key_errors = webui._validate_secret_commit_operations(
        {
            "config": cfg,
            "secret_copies": [{"from": "BOT_A_CLIENT_SECRET", "to": "QQ_BOT_B_SECRET"}],
        }
    )
    assert any("复用变量名无效" in e for e in bad_key_errors)

    # Overlap with secret_updates rejected
    _, _, _, _, _, overlap_errors = webui._validate_secret_commit_operations(
        {
            "config": cfg,
            "secret_updates": {"BOT_B_CLIENT_SECRET": "val"},
            "secret_copies": [{"from": "BOT_A_CLIENT_SECRET", "to": "BOT_B_CLIENT_SECRET"}],
        }
    )
    assert any("交叉" in e for e in overlap_errors)

    # Source cannot be simultaneously removed
    _, _, _, _, _, src_rm_errors = webui._validate_secret_commit_operations(
        {
            "config": cfg,
            "secret_removes": ["BOT_A_CLIENT_SECRET"],
            "secret_copies": [{"from": "BOT_A_CLIENT_SECRET", "to": "BOT_B_CLIENT_SECRET"}],
        }
    )
    assert any("删除或迁移" in e for e in src_rm_errors)

    # Duplicate target rejected
    _, _, _, _, _, dup_errors = webui._validate_secret_commit_operations(
        {
            "config": cfg,
            "secret_copies": [
                {"from": "BOT_A_CLIENT_SECRET", "to": "BOT_C_CLIENT_SECRET"},
                {"from": "BOT_D_CLIENT_SECRET", "to": "BOT_C_CLIENT_SECRET"},
            ],
        }
    )
    assert any("目标变量不能重复" in e for e in dup_errors)


def test_commit_config_and_secrets_copies_without_removing_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_path = tmp_path / "config.json"
    env_path = tmp_path / ".env"
    env_path.write_text("BOT_A_CLIENT_SECRET='super-secret-value'\n", encoding="utf-8")
    monkeypatch.setenv("BOT_A_CLIENT_SECRET", "super-secret-value")
    monkeypatch.delenv("BOT_B_CLIENT_SECRET", raising=False)

    res = config_service.commit_config_and_secrets(
        _base_config(),
        secret_copies=[{"from": "BOT_A_CLIENT_SECRET", "to": "BOT_B_CLIENT_SECRET"}],
        config_path=cfg_path,
        env_path=env_path,
    )
    assert res["copied"] == [{"from": "BOT_A_CLIENT_SECRET", "to": "BOT_B_CLIENT_SECRET"}]
    assert "BOT_B_CLIENT_SECRET" in res["updated"]
    assert res["removed"] == []
    env_text = env_path.read_text(encoding="utf-8")
    assert "BOT_A_CLIENT_SECRET='super-secret-value'" in env_text
    assert "BOT_B_CLIENT_SECRET='super-secret-value'" in env_text
    assert config_service.os.environ.get("BOT_B_CLIENT_SECRET") == "super-secret-value"


def test_commit_config_and_secrets_missing_copy_source_rolls_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_path = tmp_path / "config.json"
    env_path = tmp_path / ".env"
    cfg_path.write_text('{"before": true}\n', encoding="utf-8")
    env_path.write_text("KEEP_TOKEN='keep'\n", encoding="utf-8")
    monkeypatch.delenv("MISSING_BOT_CLIENT_SECRET", raising=False)

    with pytest.raises(ValueError, match="来源变量不存在或为空"):
        config_service.commit_config_and_secrets(
            _base_config(),
            secret_copies=[{"from": "MISSING_BOT_CLIENT_SECRET", "to": "BOT_B_CLIENT_SECRET"}],
            config_path=cfg_path,
            env_path=env_path,
        )

    assert cfg_path.read_text(encoding="utf-8") == '{"before": true}\n'
    assert env_path.read_text(encoding="utf-8") == "KEEP_TOKEN='keep'\n"
