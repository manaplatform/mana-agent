from __future__ import annotations

from mana_agent.config import provider_credentials
from mana_agent.config.user_config import load_effective_settings, save_user_secrets, secrets_file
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
    assert load_effective_settings()["OPENAI_API_KEY"] == "test-keyring-value"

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
