import pytest

from app.kg import settings
from app.kg.settings import KgSettings, KgSettingsError, load, password


def test_defaults_are_off_and_safe():
    config = load({})
    assert config == KgSettings()
    assert config.enabled is False and config.graph_enabled is False
    assert config.kg_env == "dev" and config.database == "neo4j"
    assert config.max_depth == 2 and config.max_kg_only_chunks == 1 and config.search_mode == 'auto' and config.deep_enabled is False and 0 < config.fusion_weight <= 0.5


def test_blank_values_keep_the_defaults():
    assert load({"KG_ENABLED": "", "KG_GRAPH_ENABLED": "  ", "KG_TIMEOUT_MS": ""}) == KgSettings()


@pytest.mark.parametrize("raw,expected", [("1", True), ("true", True), ("YES", True), ("on", True), ("0", False), ("false", False), ("off", False)])
def test_flags_parse(raw, expected):
    assert load({"KG_ENABLED": raw}).enabled is expected
    assert load({"KG_GRAPH_ENABLED": raw}).graph_enabled is expected


def test_flags_are_independent():
    config = load({"KG_ENABLED": "1"})
    assert config.enabled is True and config.graph_enabled is False


def test_bad_flag_value_is_rejected_not_guessed():
    with pytest.raises(KgSettingsError, match="KG_ENABLED"):
        load({"KG_ENABLED": "maybe"})


@pytest.mark.parametrize("variable,value", [
    ("KG_TIMEOUT_MS", "10"), ("KG_TIMEOUT_MS", "abc"), ("KG_MAX_DEPTH", "4"), ("KG_MAX_DEPTH", "0"), ("KG_SEARCH_MODE", "turbo"), ("KG_MAX_CHUNKS", "0"),
    ("KG_MAX_KG_ONLY_CHUNKS", "6"), ("KG_MIN_CONFIDENCE", "1.5"), ("KG_FUSION_WEIGHT", "0"), ("KG_FUSION_WEIGHT", "1.1"),
    ("KG_FUSION_WEIGHT", "nan"), ("KG_BREAKER_FAILURES", "0"), ("KG_BREAKER_RESET_SECONDS", "0"), ("NEO4J_CONNECT_TIMEOUT", "0"),
    ("KG_ENV", "Prod Env"), ("KG_ENV", "1dev"),
])
def test_out_of_range_values_name_the_variable(variable, value):
    with pytest.raises(KgSettingsError, match=variable):
        load({variable: value})


def test_all_bad_variables_are_reported_together():
    with pytest.raises(KgSettingsError) as error:
        load({"KG_MAX_DEPTH": "9", "KG_MIN_CONFIDENCE": "2", "KG_ENABLED": "x"})
    message = str(error.value)
    assert "KG_MAX_DEPTH" in message and "KG_MIN_CONFIDENCE" in message and "KG_ENABLED" in message


@pytest.mark.parametrize("uri", ["http://x:7687", "bolt://user:pw@host:7687", "bolt://", "host:7687", "bolt://a b:7687"])
def test_uri_must_be_a_plain_bolt_address(uri):
    with pytest.raises(KgSettingsError, match="NEO4J_URI"):
        load({"NEO4J_URI": uri})


@pytest.mark.parametrize("uri", ["bolt://localhost:7687", "bolt://neo4j:7687", "neo4j://graph.local", "bolt+s://host:7687"])
def test_good_uris_are_accepted(uri):
    assert load({"NEO4J_URI": uri}).neo4j_uri == uri


def test_the_password_is_not_part_of_the_settings():
    env = {"NEO4J_PASSWORD": "super-secret-value"}
    config = load(env)
    assert "super-secret-value" not in repr(config) and "password" not in {f for f in KgSettings.__dataclass_fields__}
    assert password(env) == "super-secret-value"
    assert password({}) == ""


def test_error_messages_never_contain_the_password():
    with pytest.raises(KgSettingsError) as error:
        load({"NEO4J_PASSWORD": "super-secret-value", "KG_MAX_DEPTH": "9"})
    assert "super-secret-value" not in str(error.value)


def test_reads_the_real_environment_each_time(monkeypatch):
    monkeypatch.delenv("KG_ENABLED", raising=False)
    assert settings.load().enabled is False
    monkeypatch.setenv("KG_ENABLED", "1")
    assert settings.load().enabled is True
