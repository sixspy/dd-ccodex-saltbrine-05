"""F05 争用辅助：折光采位并发双请求。

并发发起两条蒸发池折光现场采集，返回每个采位的结果；供
tests/sb_f05_stub_race.py 断言「双写皆不得以缓存顶替实测盐度」。
"""
from __future__ import annotations

import threading
from typing import Any, Dict, Iterable, Tuple

from backend.policy import PolicyViolation


def run_dual_refract_sampling(
    flow,
    actor,
    pool_codes: Iterable[str],
) -> Dict[str, Tuple[str, Any]]:
    """并发跑多个折光采位。

    返回 {pool_code: ("ok", row) | ("fail", code) | ("error", repr)}。
    """
    codes = list(pool_codes)
    barrier = threading.Barrier(len(codes))
    results: Dict[str, Tuple[str, Any]] = {}
    lock = threading.Lock()

    def worker(code: str) -> None:
        try:
            barrier.wait(timeout=5)
            row = flow.sample_from_refract_live(actor, code, 30.0, None, False)
            outcome: Tuple[str, Any] = ("ok", row)
        except PolicyViolation as exc:
            outcome = ("fail", exc.code)
        except Exception as exc:  # noqa: BLE001 - 收集线程内异常供断言
            outcome = ("error", repr(exc))
        with lock:
            results[code] = outcome

    threads = [threading.Thread(target=worker, args=(code,)) for code in codes]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    return results
