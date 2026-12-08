import unittest
from unittest.mock import patch

from starlette.requests import Request
from starlette.responses import JSONResponse

from backend import main

HOST = "tracker.example-tailnet.ts.net"
ORIGIN = f"https://{HOST}"


class RequestSecurityTest(unittest.IsolatedAsyncioTestCase):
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
