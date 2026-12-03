"""外置折光盐度计空桩 — 未接通不得使用缓存顶替。

F05 口径：
- 断桩/结霜期间，任何读口径都不得把缓存当作实测盐度返回或落库；
- 落库须与「存活态」同事务核验（probe_token + 连接纪元），读后掉线即失败；
- 板缘结霜须铲霜复测（live 重读）后方可录入，缓存不得加热代替吹拂；
- 心跳与写口灯同色：green=可写，amber=待复测/未取到 live，red=断桩。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class RefractProbeState:
    connected: bool = False
    last_error: str = ""
    cable_id: str = ""
    firmware: str = ""
    frosted: bool = False
    frost_reason: str = ""


class RefractometerStub:
    """模拟 RS485 折光仪驱动；默认未接线。"""

    def __init__(self) -> None:
        self.state = RefractProbeState()
        self._last_live_brix: Optional[float] = None
        self._history: List[Dict[str, Any]] = []
        self._epoch: int = 0
        self._heartbeat: int = 0
        self._last_live_at: Optional[str] = None

    # ---- 连接生命周期 -------------------------------------------------
    def connect(self, cable_id: str) -> Dict[str, Any]:
        if not cable_id:
            return {"ok": False, "reason": "线束编号为空"}
        self.state.connected = True
        self.state.cable_id = cable_id
        self.state.firmware = "RFX-0.0-stub"
        self.state.last_error = ""
        self._epoch += 1  # 每次接通开启新的存活纪元
        return {"ok": True, "cable_id": cable_id, "firmware": self.state.firmware}

    def disconnect(self) -> None:
        self.state.connected = False
        self.state.cable_id = ""
        self.state.last_error = "已断开"
        self._epoch += 1  # 掉线即作废旧 token

    # ---- 结霜与铲霜复测 ----------------------------------------------
    def mark_frost(self, reason: str = "") -> Dict[str, Any]:
        self.state.frosted = True
        self.state.frost_reason = reason or "折光板缘结霜"
        return {"ok": True, "frosted": True, "reason": self.state.frost_reason}

    def defrost_and_retest(self) -> Dict[str, Any]:
        """铲霜后当场复测；断桩状态禁止空铲，缓存不得当作复测。"""
        if not self.state.connected:
            return {"ok": False, "source": "disconnected", "reason": "断桩状态禁止空铲复测"}
        self.state.frosted = False
        self.state.frost_reason = ""
        payload = self._perform_live_read()
        payload["defrosted"] = True
        return payload

    # ---- 读口径 -------------------------------------------------------
    def read_live_brix(self, allow_cache: bool = False) -> Dict[str, Any]:
        if not self.state.connected:
            if allow_cache and self._last_live_brix is not None:
                return {
                    "ok": False,
                    "source": "cache_forbidden",
                    "reason": "折光仪未接通，禁止使用缓存顶替",
                }
            return {"ok": False, "source": "disconnected", "reason": "折光仪未接通"}
        if self.state.frosted:
            return {
                "ok": False,
                "source": "frost_forbidden",
                "reason": "折光板缘结霜，须铲霜复测后方可录入",
            }
        return self._perform_live_read()

    def _perform_live_read(self) -> Dict[str, Any]:
        simulated = 20.5 + (len(self._history) % 7) * 0.3
        self._last_live_brix = simulated
        self._heartbeat += 1
        self._last_live_at = datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
        payload = {
            "ok": True,
            "source": "live",
            "brix": round(simulated, 2),
            "cable_id": self.state.cable_id,
            "probe_token": self._epoch,
            "heartbeat": self._heartbeat,
            "read_at": self._last_live_at,
        }
        self._history.append(payload)
        return payload

    # ---- 存活态核验 ---------------------------------------------------
    def live_guard(self) -> Dict[str, Any]:
        """供落库事务核验；probe_token 与当前连接纪元不一致即视为失效。"""
        if not self.state.connected:
            reason = "折光仪未接通"
        elif self.state.frosted:
            reason = "折光板缘结霜未复测"
        else:
            reason = ""
        return {
            "live": self.state.connected and not self.state.frosted,
            "reason": reason,
            "probe_token": self._epoch,
            "connected": self.state.connected,
            "frosted": self.state.frosted,
        }

    def beat_color(self) -> str:
        if not self.state.connected:
            return "red"
        if self.state.frosted:
            return "amber"
        if self._heartbeat == 0:
            return "amber"
        return "green"

    def status(self) -> Dict[str, Any]:
        beat = self.beat_color()
        return {
            "connected": self.state.connected,
            "cable_id": self.state.cable_id,
            "firmware": self.state.firmware,
            "last_error": self.state.last_error,
            "frosted": self.state.frosted,
            "frost_reason": self.state.frost_reason,
            "has_cache": self._last_live_brix is not None,
            "cache_usable": False,
            "heartbeat": self._heartbeat,
            "last_live_at": self._last_live_at,
            "probe_token": self._epoch,
            "beat_color": beat,
            "healthy": beat == "green",
            "write_allowed": beat == "green",
        }

    def reset_for_tests(self) -> None:
        self.state = RefractProbeState()
        self._last_live_brix = None
        self._history.clear()
        self._epoch = 0
        self._heartbeat = 0
        self._last_live_at = None


_GLOBAL_STUB = RefractometerStub()


def get_refract_stub() -> RefractometerStub:
    return _GLOBAL_STUB
