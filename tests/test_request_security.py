import unittest
from unittest.mock import Mock, patch

from httpx import ASGITransport, AsyncClient
from starlette.requests import Request
from starlette.responses import JSONResponse

from backend import main

HOST = "tracker.example-tailnet.ts.net"
ORIGIN = f"https://{HOST}"


class RequestSecurityTest(unittest.IsolatedAsyncioTestCase):
    async def test_desktop_control_requires_a_background_instance_and_token(self):
        path = "/api/desktop/instance"
        headers = {"X-Tracker": "local"}
        async with AsyncClient(
            transport=ASGITransport(app=main.app), base_url="http://127.0.0.1:8080"
        ) as client:
            self.assertEqual((await client.get(path)).status_code, 404)
            self.assertEqual(
                (await client.post(path, headers=headers)).status_code, 404
            )
            shutdown = Mock()
            instance = {
                "checkout": "checkout",
                "workspace": "workspace",
                "background": True,
            }
            with (
                patch.object(main.app.state, "desktop_instance", instance, create=True),
                patch.object(
                    main.app.state,
                    "desktop_control",
                    ("test-token", shutdown),
                    create=True,
                ),
            ):
                self.assertEqual((await client.get(path)).json(), instance)
                for supplied in (
                    headers,
                    {**headers, "Authorization": "Bearer wrong"},
                    {"Authorization": "Bearer test-token"},
                    {
                        **headers,
                        "Authorization": "Bearer test-token",
                        "Origin": "https://other.test",
                    },
                ):
                    self.assertEqual(
                        (await client.post(path, headers=supplied)).status_code, 403
                    )
                shutdown.assert_not_called()
                result = await client.post(
                    path, headers={**headers, "Authorization": "Bearer test-token"}
                )
                self.assertEqual(result.status_code, 200)
                shutdown.assert_called_once_with()

    async def request(self, host, origin=None, marker="local", method="POST"):
        headers = [(b"host", host.encode())]
        if origin is not None:
            headers.append((b"origin", origin.encode()))
        if marker is not None:
            headers.append((b"x-tracker", marker.encode()))
        request = Request(
            {"type": "http", "method": method, "path": "/api/test", "headers": headers}
        )

        async def handler(_request):
            return JSONResponse({"ok": True})

        return await main.guards(request, handler)

    async def test_localhost_and_opt_in(self):
        with patch.multiple(main, TAILSCALE_HOST="", TAILSCALE_ORIGIN=""):
            for host in ("localhost:8080", "127.0.0.1:8080"):
                response = await self.request(host, f"http://{host}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual((await self.request(HOST, ORIGIN)).status_code, 400)

    async def test_tailscale_requires_exact_https_origin_and_tracker_header(self):
        with patch.multiple(main, TAILSCALE_HOST=HOST, TAILSCALE_ORIGIN=ORIGIN):
            self.assertEqual((await self.request(HOST, ORIGIN)).status_code, 200)
            self.assertEqual((await self.request(HOST, method="GET")).status_code, 200)
            for origin in (
                "null",
                f"http://{HOST}",
                ORIGIN + "/",
                "https://unapproved.test",
            ):
                with self.subTest(origin=origin):
                    self.assertEqual(
                        (await self.request(HOST, origin)).status_code, 403
                    )
            self.assertEqual(
                (await self.request(HOST, ORIGIN, marker=None)).status_code, 403
            )
            self.assertEqual(
                (await self.request("localhost:8080", ORIGIN)).status_code, 403
            )
            self.assertEqual(
                (
                    await self.request(HOST, "https://unapproved.test", method="GET")
                ).status_code,
                403,
            )

    async def test_rejects_unapproved_hosts_even_for_reads(self):
        with patch.multiple(main, TAILSCALE_HOST=HOST, TAILSCALE_ORIGIN=ORIGIN):
            for host in (
                "other.example-tailnet.ts.net",
                HOST + ".invalid",
                HOST + ":8080",
                "127.0.0.2",
            ):
                with self.subTest(host=host):
                    self.assertEqual(
                        (await self.request(host, method="GET")).status_code, 400
                    )
