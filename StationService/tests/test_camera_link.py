"""Control host <-> camera host link: optional, fail closed, never on the stop path."""
import asyncio
import time

import httpx

from alterego_station.camera_link import CameraLink, HttpCameraLink
from alterego_station.config import StationConfig
from alterego_station.controller import StationController
from alterego_station.gripper import SimGripper
from alterego_station.motion import SimMotion
from conftest import Rig

from test_controller import moved


def test_unreachable_camera_host_blocks_motion_after_grace(rig):
    rig.acquire(); rig.home()
    rig.hold(vx=1.0, ticks=3)
    rig.camera.reachable = False
    before = rig.pos
    rig.hold(vx=1.0, ticks=25)                # 1 s without reports: tolerated (< stale_s)
    assert moved(before, rig.pos)
    rig.hold(vx=1.0, ticks=60)                # past stale_s (3 s): blocked, fail closed
    assert "CAMERA_HOST_UNREACHABLE" in rig.ctl.gate_reasons
    start = rig.pos
    rig.hold(vx=1.0, ticks=10)
    assert not moved(start, rig.pos, eps=0.01)
    view = rig.ctl.telemetry(rig.sid)["camera"]
    assert view["monitored"] and not view["reachable"] and view["state"] == "UNREACHABLE"
    assert rig.ctl.telemetry(rig.sid)["state"] == "CAMERA_UNAVAILABLE"
    rig.camera.reachable = True
    rig.hold(vx=1.0, ticks=10)
    assert moved(start, rig.pos)


def test_not_monitored_relies_on_client_video_only(make_rig):
    r = make_rig()
    r.ctl.camera = CameraLink()
    r.acquire(); r.home()
    view = r.ctl.telemetry(r.sid)["camera"]
    assert not view["monitored"] and view["state"] == "NOT_MONITORED"
    assert r.ctl.health()["camera"]["ok"]
    start = r.pos
    r.hold(vx=1.0, video_fresh=False, video_age_ms=5000, ticks=5)
    assert not moved(start, r.pos) and "CLIENT_VIDEO_STALE" in r.ctl.gate_reasons
    r.hold(vx=1.0, ticks=10)
    assert moved(start, r.pos)


def _link(handler, clock=time.monotonic):
    return HttpCameraLink("http://camera-host:8780", "ALTEREGO_CAMERA_TOKEN", stale_s=3.0,
                          transport=httpx.MockTransport(handler), clock=clock)


def test_http_link_parses_report_and_sends_token(monkeypatch):
    monkeypatch.setenv("ALTEREGO_CAMERA_TOKEN", "cam-token-not-a-secret")
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"type": "camera.status", "live": True, "state": "LIVE", "kind": "v4l2",
                                         "label": "USB WEBCAM", "layout": "mono", "simulated": False,
                                         "streams": [{"stream": "station_cam", "rtsp_path": "/station_cam",
                                                      "last_frame_age_s": 0.1}]})
    link = _link(handler)
    asyncio.run(link.poll_once())
    assert seen["auth"] == "Bearer cam-token-not-a-secret"
    v = link.view()
    assert v["live"] and v["reachable"] and v["stream"] == "station_cam" and link.block_reason(time.monotonic()) is None


def test_http_link_rejected_token_and_garbage_fail_closed():
    t = [0.0]
    link = _link(lambda r: httpx.Response(401), clock=lambda: t[0])
    asyncio.run(link.poll_once())
    assert link.block_reason(t[0]) == "CAMERA_HOST_UNREACHABLE" and "token" in link.view()["message"]
    link2 = _link(lambda r: httpx.Response(200, json={"hello": 1}), clock=lambda: t[0])
    asyncio.run(link2.poll_once())
    assert link2.block_reason(t[0]) == "CAMERA_HOST_UNREACHABLE"
    link3 = _link(lambda r: httpx.Response(200, json={"type": "camera.status", "live": False,
                                                      "state": "EXPIRED"}), clock=lambda: t[0])
    asyncio.run(link3.poll_once())
    assert link3.block_reason(t[0]) == "CAMERA_UNAVAILABLE"


def test_hung_camera_host_never_delays_the_control_tick_or_stop():
    """A camera host that never answers must not slow the control loop or E-stop."""
    async def scenario():
        async def hang(request):
            await asyncio.sleep(3600)

        cfg = StationConfig.simulated()
        cfg.camera_host.url = "http://camera-host:8780"
        link = HttpCameraLink(cfg.camera_host.url, cfg.camera_host.token_env, poll_s=0.2, timeout_s=1.0,
                              transport=httpx.MockTransport(hang))
        ctl = StationController(cfg, SimMotion(cfg.teleop), SimGripper(), link, Rig().ctl.cal)
        await link.start()
        await asyncio.sleep(0.05)               # poll is now in flight and hanging
        t0 = time.perf_counter()
        for _ in range(10):
            await ctl.tick()
        await ctl.handle(ctl.open_session("t").session_id, {"v": 1, "type": "station.estop", "id": "e1",
                                                            "reason": "test"})
        elapsed = time.perf_counter() - t0
        await link.close()
        return elapsed, ctl

    loop = asyncio.new_event_loop()
    try:
        elapsed, ctl = loop.run_until_complete(scenario())
    finally:
        loop.close()
    assert elapsed < 0.5, elapsed
    assert ctl.estop.latched
    assert "CAMERA_HOST_UNREACHABLE" in ctl.gate_reasons
