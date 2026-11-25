import pytest

from app.kg.graphstore import driver as graph_driver
from app.kg.graphstore.driver import GraphUnavailable, translate
from tests.fake_neo4j import FakeDriver


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in ("NEO4J_PASSWORD", "NEO4J_URI", "NEO4J_DATABASE", "KG_GRAPH_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    graph_driver.reset_for_tests(None)
    yield
    graph_driver.reset_for_tests(None)


@pytest.mark.parametrize("name,code", [("AuthError", "GRAPH_AUTH_FAILED"), ("Forbidden", "GRAPH_AUTH_FAILED"), ("ServiceUnavailable", "GRAPH_UNAVAILABLE"),
                                       ("SessionExpired", "GRAPH_UNAVAILABLE"), ("ConnectionRefusedError", "GRAPH_UNAVAILABLE"), ("Other", "GRAPH_ERROR")])
def test_driver_errors_map_to_codes(name, code):
    assert translate(type(name, (Exception,), {})("text with a secret")).code == code


def test_without_a_password_no_driver_is_created():
    with pytest.raises(GraphUnavailable) as error:
        graph_driver.get_driver()
    assert error.value.code == "GRAPH_NOT_CONFIGURED"


def test_verify_never_raises_and_hides_error_text():
    result = graph_driver.verify()
    assert result == {"ok": False, "error_code": "GRAPH_NOT_CONFIGURED"}
    driver = FakeDriver()
    assert graph_driver.verify(driver) == {"ok": True, "database": "neo4j"}


def test_session_uses_the_configured_database_and_translates_failures(monkeypatch):
    monkeypatch.setenv("NEO4J_DATABASE", "neo4j")
    driver = FakeDriver()
    with graph_driver.session(driver) as opened:
        assert opened is not None
    assert driver.opened == 1

    class Boom(FakeDriver):
        def session(self, database=None):
            raise type("ServiceUnavailable", (Exception,), {})("bolt://host secret")

    with pytest.raises(GraphUnavailable) as error:
        with graph_driver.session(Boom()):
            pass
    assert error.value.code == "GRAPH_UNAVAILABLE" and "secret" not in str(error.value)


def test_close_is_safe_twice():
    graph_driver.reset_for_tests(FakeDriver())
    graph_driver.close()
    graph_driver.close()


def test_importing_the_kg_does_not_open_a_connection_or_load_the_neo4j_package():
    import subprocess
    import sys
    code = ("import sys; import app.kg, app.kg.settings, app.kg.access, app.kg.health, app.kg.graphstore.driver, app.kg.graphstore.schema; "
            "print('neo4j' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
