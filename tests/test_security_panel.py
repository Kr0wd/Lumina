"""The web panel is local by default and refuses cross-origin and malformed control requests."""
import asyncio

import pytest
from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

import app
from engine import config_manager
from engine.config_manager import ConfigManager, validate_update
from engine.security import bind_host, lan_mode


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.delenv("LUMINA_LAN", raising=False)
    monkeypatch.delenv("LUMINA_TOKEN", raising=False)
    monkeypatch.setattr(config_manager, "_GLOBAL_CONFIG_MANAGER", ConfigManager(tmp_path / "config.json"))
    monkeypatch.setattr("sys.argv", ["lumina"])


def _run(coro_fn):
    async def go():
        station = app.WebStation(None, None, None, None)
        async with TestClient(TestServer(station.app)) as client:
            return await coro_fn(client)
    return asyncio.run(go())


def test_default_bind_is_loopback(monkeypatch):
    assert bind_host() == "127.0.0.1"
    assert not lan_mode()
    monkeypatch.setattr("sys.argv", ["lumina", "--lan"])
    assert bind_host() == "0.0.0.0"
    monkeypatch.setattr("sys.argv", ["lumina"])
    monkeypatch.setenv("LUMINA_LAN", "1")
    assert bind_host() == "0.0.0.0"


def test_cross_origin_websocket_is_403():
    async def go(client):
        with pytest.raises(WSServerHandshakeError) as exc:
            await client.ws_connect("/ws", headers={"Origin": "http://evil.example"})
        return exc.value.status
    assert _run(go) == 403


def test_same_origin_websocket_is_accepted():
    async def go(client):
        origin = f"http://{client.server.host}:{client.server.port}"
        ws = await client.ws_connect("/ws", headers={"Origin": origin})
        await ws.close()
        return True
    assert _run(go)


def test_cross_origin_config_post_is_403_and_changes_nothing():
    async def go(client):
        resp = await client.post("/api/config", json={"master_brightness": 5},
                                 headers={"Origin": "http://evil.example"})
        got = await (await client.get("/api/config")).json()
        return resp.status, got["master_brightness"]
    status, brightness = _run(go)
    assert status == 403 and brightness != 5


def test_foreign_host_header_is_403():
    async def go(client):
        return (await client.get("/api/config", headers={"Host": "attacker.example"})).status
    assert _run(go) == 403


def test_same_origin_config_post_applies_valid_values():
    async def go(client):
        origin = f"http://{client.server.host}:{client.server.port}"
        resp = await client.post("/api/config", json={"master_brightness": 40, "wled_host": "strip.local"},
                                 headers={"Origin": origin})
        return resp.status, await resp.json()
    status, body = _run(go)
    assert status == 200 and body["master_brightness"] == 40 and body["wled_host"] == "strip.local"


def test_config_post_rejects_bad_wled_host():
    async def go(client):
        resp = await client.post("/api/config", json={"wled_host": "evil.example.com"})
        return resp.status, await resp.json()
    status, body = _run(go)
    assert status == 400 and "wled_host" in body["error"]


def test_lan_token_is_required_when_set(monkeypatch):
    monkeypatch.setenv("LUMINA_LAN", "1")
    monkeypatch.setenv("LUMINA_TOKEN", "s3cret")

    async def go(client):
        denied = await client.post("/api/config", json={"speed": 1.5})
        allowed = await client.post("/api/config", json={"speed": 1.5},
                                    headers={"Authorization": "Bearer s3cret"})
        return denied.status, allowed.status
    assert _run(go) == (401, 200)


@pytest.mark.parametrize("host", ["192.168.1.100", "10.0.0.7", "wled-strip.local"])
def test_wled_host_accepts_ipv4_and_local_names(host):
    assert validate_update({"wled_host": host}) == {"wled_host": host}


@pytest.mark.parametrize("host", ["", "999.1.1.1", "example.com", "http://1.2.3.4", "a..local", 5, None])
def test_wled_host_rejects_everything_else(host):
    with pytest.raises(ValueError):
        validate_update({"wled_host": host})


@pytest.mark.parametrize("field,value", [
    ("master_brightness", 101), ("master_brightness", True), ("speed", 9), ("sensitivity", 0),
    ("solid_rgb", [1, 2]), ("solid_rgb", [1, 2, 300]), ("solid_hex", "red"), ("color_order", "rrr"),
    ("wled_port", 70000), ("power_on", 1), ("mode", "x" * 100),
])
def test_out_of_range_values_are_rejected(field, value):
    with pytest.raises(ValueError):
        validate_update({field: value})


def test_unknown_fields_are_dropped():
    assert validate_update({"nope": 1, "speed": 1.0}) == {"speed": 1.0}
