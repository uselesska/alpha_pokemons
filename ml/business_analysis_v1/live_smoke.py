"""Live dispatch stays disabled until ML-03.3 monetary preflight is verified."""

import httpx


def smoke_client(*, transport=None):
    """Default HTTPX preserves environment proxies and TLS; mocks remain injectable."""
    return httpx.Client(timeout=90, follow_redirects=False, transport=transport)


def main():
    # The historical unknown-cost exception does not authorize ML-03.3 dispatch.
    raise SystemExit(
        "monetary_control_unverified: tariff and shared gateway-unit budget required"
    )


if __name__ == "__main__":
    main()
