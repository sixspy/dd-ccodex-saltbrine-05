"""F05 · 争用：并发双请求不得以缓存顶替实测盐度。"""
from __future__ import annotations

import threading

from backend.identity import OperatorProfile
from backend.refract_stub import get_refract_stub
from race_sb_f05_refract_cache import run_dual_refract_sampling
from conftest import login_writer

LIVE = "/api/evap/readings/live"


def _evap_rows(store) -> int:
    return store.fetch_one("SELECT COUNT(*) AS c FROM sb_evap_reading")["c"]


def test_dual_refract_slots_reject_cache_under_race(client, monkeypatch):
    c, store = client
    login_writer(c)
    stub = get_refract_stub()
    stub.connect("CBL-F05-RACE")
    stub._last_live_brix = 33.3  # 争用窗口内诱饵缓存

    actor = OperatorProfile(
        id=1,
        username="salter",
        role="writer",
        display_name="晒盐员·韩潮",
    )
    from backend.evaporate_flow import EvaporateReadingFlow

    flow = EvaporateReadingFlow(store)
    before = _evap_rows(store)

    real_read = stub.read_live_brix
    guard = threading.Lock()
    calls = {"n": 0}
    drop_done = threading.Event()

    def gated_read(allow_cache: bool = False):
        payload = real_read(allow_cache=allow_cache)
        with guard:
            calls["n"] += 1
            order = calls["n"]
        if order == 1:
            stub.disconnect()
            drop_done.set()
        else:
            # 第二个采位要么已被掉线拦住，要么等在掉线完成后才返回
            drop_done.wait(timeout=3)
        return payload

    monkeypatch.setattr(stub, "read_live_brix", gated_read)

    results = run_dual_refract_sampling(flow, actor, ["ZF-F05-R1", "ZF-F05-R2"])

    assert set(results) == {"ZF-F05-R1", "ZF-F05-R2"}
    assert all(kind != "ok" for kind, _ in results.values()), results
    assert all(
        code in {"REFRACT_OFF", "REFRACT_FROST"}
        for kind, code in results.values()
        if kind == "fail"
    ), results
    assert _evap_rows(store) == before
    assert store.fetch_one(
        "SELECT COUNT(*) AS c FROM sb_evap_reading WHERE pool_code IN ('ZF-F05-R1','ZF-F05-R2')"
    )["c"] == 0
