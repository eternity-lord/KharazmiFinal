import pytest
from fastapi import HTTPException

from payment_gateways import get_payment_gateway
from routers import finance
from services import payments


@pytest.mark.parametrize("environment", [None, "prod-typo", "production", "test", "development"])
def test_mock_gateway_requires_explicit_safe_environment(monkeypatch, environment):
    if environment is None:
        monkeypatch.delenv("ENV", raising=False)
    else:
        monkeypatch.setenv("ENV", environment)
    monkeypatch.setattr(payments, "PAYMENT_GATEWAY_ENABLED", True)
    monkeypatch.setattr(finance, "PAYMENT_GATEWAY_ENABLED", True)

    allowed = environment in ("test", "development")
    if allowed:
        assert get_payment_gateway("zarinpal") is not None
        assert finance.mock_payment_page("zarinpal", "test-ref", 1, "/callback?id=1").status_code == 200
        # A missing row demonstrates that the callback passed the environment guard.
        class EmptyQuery:
            def filter(self, *args):
                return self

            def first(self):
                return None

        class EmptyDatabase:
            def query(self, *args):
                return EmptyQuery()

        with pytest.raises(HTTPException) as error:
            payments.payment_callback(None, 1, "SUCCESS", "test-ref", EmptyDatabase())
        assert error.value.status_code == 404
    else:
        with pytest.raises(RuntimeError):
            get_payment_gateway("zarinpal")
        with pytest.raises(HTTPException) as error:
            finance.mock_payment_page("zarinpal", "test-ref", 1, "/callback?id=1")
        assert error.value.status_code == 404
        with pytest.raises(HTTPException) as error:
            payments.payment_callback(None, 1, "SUCCESS", "test-ref", None)
        assert error.value.status_code == 500
