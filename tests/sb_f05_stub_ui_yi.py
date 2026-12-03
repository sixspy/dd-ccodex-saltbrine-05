"""F05 · 乙侧巡检页口径。

空桩巡检页不得在断桩/结霜/仅剩缓存时亮「满桩假绿」；
蒸发写口灯须与折光桩心跳同色。
"""
from __future__ import annotations

from backend.refract_stub import get_refract_stub
from conftest import login_writer


def test_status_never_false_green_with_only_cache(client):
    c, _store = client
    login_writer(c)
    stub = get_refract_stub()
    stub._last_live_brix = 24.0  # 只有缓存，桩并未接通

    body = c.get("/api/stubs/refract/status").json()

    assert body["connected"] is False
    assert body["has_cache"] is True
    assert body["cache_usable"] is False
    assert body["healthy"] is False
    assert body["beat_color"] == "red"


def test_frosted_stub_is_amber_not_green(client):
    c, _store = client
    login_writer(c)
    stub = get_refract_stub()
    stub.connect("CBL-F05-UI")
    stub.mark_frost("板缘水珠连串")

    body = c.get("/api/stubs/refract/status").json()

    assert body["frosted"] is True
    assert body["healthy"] is False
    assert body["beat_color"] == "amber"


def test_green_only_after_live_defrost_retest(client):
    c, _store = client
    login_writer(c)
    stub = get_refract_stub()
    stub.connect("CBL-F05-UI")
    stub.mark_frost("板缘水珠连串")

    retest = stub.defrost_and_retest()
    assert retest["ok"] is True

    body = c.get("/api/stubs/refract/status").json()
    assert body["frosted"] is False
    assert body["healthy"] is True
    assert body["beat_color"] == "green"
    assert body["heartbeat"] >= 1


def test_stub_inspection_page_exposes_heartbeat_and_defrost(client):
    c, _store = client
    login_writer(c)

    page = c.get("/stubs").text
    assert 'id="sb-refract-heartbeat"' in page
    assert 'id="sb-refract-defrost"' in page
    assert 'id="sb-refract-frost"' in page

    js = c.get("/assets/app.js").text
    assert "beat_color" in js
    assert "sb-refract-defrost" in js


def test_evaporate_write_light_follows_stub_heartbeat(client):
    c, _store = client
    login_writer(c)

    page = c.get("/evaporate").text
    assert 'id="sb-evap-write-light"' in page

    js = c.get("/assets/app.js").text
    assert "sb-evap-write-light" in js
    assert "beat_color" in js


def test_other_pages_stay_reachable(client):
    c, _store = client
    login_writer(c)
    for path in ("/index", "/seal", "/mounds"):
        resp = c.get(path)
        assert resp.status_code == 200
