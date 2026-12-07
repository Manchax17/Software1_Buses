"""Comprueba la frontera de confianza de Uvicorn sin sockets ni base de datos."""

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request
from starlette.responses import JSONResponse
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

TRUSTED_PROXY = "172.30.50.10"


async def request_identity(scope, receive, send):
    request = Request(scope)
    assert request.client is not None
    response = JSONResponse(
        {"client": list(request.client), "scheme": request.url.scheme}
    )
    await response(scope, receive, send)


@pytest.mark.parametrize(
    ("peer", "edge_client", "edge_scheme", "effective_client", "effective_scheme"),
    [
        (TRUSTED_PROXY, "198.51.100.20", "https", ["198.51.100.20", 0], "https"),
        (TRUSTED_PROXY, "2001:db8::20", "http", ["2001:db8::20", 0], "http"),
        ("172.30.50.11", "198.51.100.20", "https", ["172.30.50.11", 43000], "http"),
        ("127.0.0.1", "198.51.100.20", "https", ["127.0.0.1", 43000], "http"),
        (TRUSTED_PROXY, None, None, [TRUSTED_PROXY, 43000], "http"),
        ("172.30.50.11", None, None, ["172.30.50.11", 43000], "http"),
    ],
    ids=[
        "trusted-ipv4-https",
        "trusted-ipv6-http",
        "untrusted-neighbor",
        "untrusted-loopback",
        "trusted-without-headers",
        "untrusted-without-headers",
    ],
)
async def test_recovery_sees_only_proxy_headers_from_the_trusted_peer(
    peer, edge_client, edge_scheme, effective_client, effective_scheme
):
    headers = (
        {
            "X-Real-IP": edge_client,
            "X-Forwarded-For": edge_client,
            "X-Forwarded-Proto": edge_scheme,
        }
        if edge_client is not None
        else {}
    )
    app = ProxyHeadersMiddleware(request_identity, trusted_hosts=TRUSTED_PROXY)
    transport = ASGITransport(app=app, client=(peer, 43000))
    async with AsyncClient(transport=transport, base_url="http://portal.example.test") as client:
        response = await client.get("/api/usuarios/recuperar", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"client": effective_client, "scheme": effective_scheme}
