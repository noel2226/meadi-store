import pytest

from app.services.payment_gateways import GatewayNotConfigured, gateway_is_operational, get_gateway


@pytest.mark.parametrize("provider", ["mtn", "airtel", "pesapal", "flutterwave"])
def test_online_gateway_is_fail_closed_until_verified_adapter_is_configured(provider):
    adapter = get_gateway(provider)
    assert adapter.available is False
    assert gateway_is_operational(provider) is False
    with pytest.raises(GatewayNotConfigured):
        adapter.initiate_payment(None)


def test_unknown_provider_is_never_operational():
    assert gateway_is_operational("unknown") is False
