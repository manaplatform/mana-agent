from __future__ import annotations

import pytest

from mana_agent.config import provider_credentials
from mana_agent.config.inference_provider import credentials_from_mapping
from mana_agent.config.model_catalog import QWEN_TOKEN_PLAN_BASE_URL
from mana_agent.config.user_config import (
    change_integration_secret,
    load_effective_settings,
    load_user_config,
    save_user_config,
    save_user_secrets,
    secrets_file,
)
from mana_agent.runtime.desktop import DesktopRuntime
from mana_agent.runtime.protocol import ModelCatalogRequest


def test_provider_credential_is_read_via_settings_without_plaintext_persistence(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    saved = {}

    class TestBackend:
        def set_password(self, service, name, value):
            saved[service, name] = value

        def get_password(self, service, name):
            return saved.get((service, name))

        def delete_password(self, service, name):
            del saved[service, name]

    monkeypatch.setattr(provider_credentials, "_backend", TestBackend)
    provider_credentials.set_key("OPENAI_API_KEY", "test-keyring-value")
    settings = load_effective_settings()
    assert settings["OPENAI_API_KEY"] == "test-keyring-value"
    assert credentials_from_mapping(settings, provider="custom") == ("", "")

    def fetch_models(**connection):
        assert connection["api_key"] == "test-keyring-value"
        return [{"id": "fixture-chat", "output_modalities": ["text"]}]

    monkeypatch.setattr("mana_agent.tui.model_picker.fetch_provider_models", fetch_models)
    catalog = DesktopRuntime().settings_models(ModelCatalogRequest(provider="openai"))
    assert catalog["models"][0]["id"] == "fixture-chat"
    assert "test-keyring-value" not in repr(catalog)

    save_user_secrets({"OPENAI_API_KEY": "test-keyring-value"}, merge=False)
    assert "test-keyring-value" not in secrets_file().read_text()
    assert "test-keyring-value" not in provider_credentials._marker("OPENAI_API_KEY").read_text()

    save_user_secrets({"OPENAI_API_KEY": ""})
    assert not saved
    assert "OPENAI_API_KEY" not in provider_credentials.managed_key_names()


@pytest.mark.parametrize(("selected_provider", "legacy_url", "managed"), [
    ("custom", "https://legacy.example.test/compatible-mode/v1", False),
    ("xai", QWEN_TOKEN_PLAN_BASE_URL, True),
])
def test_legacy_custom_pair_survives_updating_openai(tmp_path, monkeypatch, selected_provider, legacy_url, managed):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    passwords = {}

    class TestBackend:
        def get_password(self, service, name):
            return passwords.get((service, name))

        def set_password(self, service, name, value):
            passwords[service, name] = value

        def delete_password(self, service, name):
            passwords.pop((service, name))

    monkeypatch.setattr(provider_credentials, "_backend", TestBackend)
    save_user_config({"MANA_AI_PROVIDER": selected_provider, "OPENAI_BASE_URL": legacy_url}, merge=False)
    old_key = "fixture-legacy-key"
    if managed:
        provider_credentials.set_key("OPENAI_API_KEY", old_key)
    else:
        save_user_secrets({"OPENAI_API_KEY": old_key})

    assert credentials_from_mapping(load_effective_settings(), provider="custom") == (old_key, legacy_url)
    assert "CUSTOM_BASE_URL" not in load_user_config()

    openai_url = "https://api.openai.com/v1"
    save_user_config({"MANA_AI_PROVIDER": "openai", "OPENAI_BASE_URL": openai_url})
    change_integration_secret("OPENAI_API_KEY", "fixture-replacement-openai-key")
    effective = load_effective_settings()
    assert credentials_from_mapping(effective, provider="custom") == (old_key, legacy_url)
    assert credentials_from_mapping(effective, provider="openai") == ("fixture-replacement-openai-key", openai_url)
    if managed:
        assert provider_credentials.read_key("CUSTOM_API_KEY") == old_key
        assert not secrets_file().exists() or old_key not in secrets_file().read_text()

    change_integration_secret("CUSTOM_API_KEY", None)
    assert credentials_from_mapping(load_effective_settings(), provider="custom") == ("", legacy_url)
