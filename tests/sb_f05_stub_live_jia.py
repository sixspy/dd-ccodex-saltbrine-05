"""F05 · 甲写法。

正式盐度落库前，须与折光空桩存活态在同一事务内核验；
核验未通过则整单失败，正式盐度行零增，禁止任何缓存顶替。
"""
from __future__ import annotations

import pytest

from backend.refract_stub import get_refract_stub
from conftest import login_writer

LIVE = "/api/evap/readings/live"


def _evap_rows(store) -> int:
    return store.fetch_one("SELECT COUNT(*) AS c FROM sb_evap_reading")["c"]


def _cache_rows(store) -> int:
    return store.fetch_one(
        "SELECT COUNT(*) AS c FROM sb_evap_reading WHERE refract_source LIKE '%cache%'"
    )["c"]


def test_disconnected_with_planted_cache_writes_zero_formal_rows(client):
    c, store = client
    login_writer(c)
    stub = get_refract_stub()
    stub._last_live_brix = 27.4  # 上周纸样 / 陈旧缓存
    before = _evap_rows(store)

    resp = c.post(LIVE, json={"pool_code": "ZF-F05-A0", "surface_temp_c": 30})

    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "REFRACT_OFF"
    assert _evap_rows(store) == before
    assert _cache_rows(store) == 0


def test_same_transaction_liveness_check_blocks_stale_row(client, monkeypatch):
    """读数返回后线缆才断开：落库事务内必须重新核验存活态。"""
    c, store = client
    login_writer(c)
    stub = get_refract_stub()
    stub.connect("CBL-F05-JIA")
    real_read = stub.read_live_brix

    def read_then_link_drops(allow_cache: bool = False):
        payload = real_read(allow_cache=allow_cache)
        stub.disconnect()  # 读与落库之间掉线
        return payload

    monkeypatch.setattr(stub, "read_live_brix", read_then_link_drops)
    before = _evap_rows(store)

    resp = c.post(LIVE, json={"pool_code": "ZF-F05-A1", "surface_temp_c": 30})

    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "REFRACT_OFF"
    assert _evap_rows(store) == before
    assert store.fetch_one(
        "SELECT COUNT(*) AS c FROM sb_evap_reading WHERE pool_code='ZF-F05-A1'"
    )["c"] == 0


def test_frost_requires_defrost_retest_before_formal_entry(client):
    c, store = client
    login_writer(c)
    stub = get_refract_stub()
    stub.connect("CBL-F05-FROST")
    stub._last_live_brix = 99.9  # 结霜时缓存里恰好有旧读数
    stub.mark_frost("折光板缘水珠连串")

    before = _evap_rows(store)
    blocked = c.post(LIVE, json={"pool_code": "ZF-F05-FROST", "surface_temp_c": 30})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "REFRACT_FROST"
    assert _evap_rows(store) == before

    # 断线状态下不能空铲，也不能拿缓存当作复测结果
    stub.disconnect()
    offline = stub.defrost_and_retest()
    assert offline["ok"] is False
    assert offline["source"] == "disconnected"

    # 接通后铲霜复测：必须返回当场实测值，而非 99.9 缓存
    stub.connect("CBL-F05-FROST")
    retest = stub.defrost_and_retest()
    assert retest["ok"] is True
    assert retest["source"] == "live"
    assert retest["brix"] != 99.9
    assert stub.status()["cache_usable"] is False

    ok = c.post(LIVE, json={"pool_code": "ZF-F05-FROST", "surface_temp_c": 30})
    assert ok.status_code == 200
    assert ok.json()["item"]["refract_source"] == "refract_live"
    assert _evap_rows(store) == before + 1
    assert _cache_rows(store) == 0
