import pytest
from manas_notes.agent.provider import OpenAICompatibleProvider, ProviderError

def test_provider_requires_model():
    with pytest.raises(ProviderError): OpenAICompatibleProvider("")

def test_provider_rejects_insecure_remote_endpoint():
    with pytest.raises(ProviderError): OpenAICompatibleProvider("model", base_url="http://example.com/v1")

def test_localhost_endpoint_allowed():
    p = OpenAICompatibleProvider("local", base_url="http://127.0.0.1:11434/v1")
    assert p.model == "local"

def test_localhost_prefix_spoof_is_rejected():
    with pytest.raises(ProviderError): OpenAICompatibleProvider("local", base_url="http://localhost.attacker.invalid/v1")
