"""The WebView2 profile outlives upgrades, so the UI must be revalidated on every load."""
import asyncio

from aiohttp.test_utils import TestClient, TestServer

import app


def _headers(path):
    async def run():
        station = app.WebStation(None, None, None, None)
        async with TestClient(TestServer(station.app)) as client:
            resp = await client.get(path)
            assert resp.status == 200
            return resp.headers

    return asyncio.run(run())


def test_index_and_static_assets_are_revalidated_every_load():
    for path in ("/", "/static/app.js", "/static/style.css"):
        assert "no-cache" in _headers(path)["Cache-Control"], path
