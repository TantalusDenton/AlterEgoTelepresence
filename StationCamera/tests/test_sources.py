"""go2rtc stream health on the camera host (Ring expiry, V4L2 unplug)."""
import asyncio

import httpx

from alterego_camera.sources import Go2rtcCamera


# ---- go2rtc camera health --------------------------------------------------------
class FakeGo2rtc:
    def __init__(self):
        self.bytes = 0
        self.consumers = [{"type": "RTSP"}]
        self.up = True

    def handler(self, request):
        if not self.up:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={
            "producers": [{"url": "ring:?device_id=x", "receivers": [{"codec": {}, "bytes": self.bytes}]}],
            "consumers": self.consumers})


def test_ring_live_view_expiry_and_recovery():
    fake = FakeGo2rtc()
    t = [0.0]
    cam = Go2rtcCamera("ring", "http://go2rtc", "station_cam", stale_s=3.0,
                       transport=httpx.MockTransport(fake.handler), clock=lambda: t[0])

    def poll(dt, add):
        t[0] += dt
        fake.bytes += add
        return asyncio.run(cam.refresh())

    assert poll(0, 0).state == "STARTING"
    assert poll(1, 5000).state == "LIVE"
    assert poll(1, 5000).live
    st = poll(4, 0)                         # Ring ended the session: bytes stop
    assert st.state == "EXPIRED" and not st.live and "Ring" in st.message
    assert poll(1, 7000).state == "LIVE"    # client reconnect started a new session
    fake.consumers = []
    assert poll(1, 0).state == "IDLE"
    fake.up = False
    assert poll(1, 0).state == "UNAVAILABLE"
    assert st.monoscopic and not st.pan_tilt


def test_v4l2_missing_device_is_unavailable():
    cam = Go2rtcCamera("v4l2", "http://go2rtc", "station_cam", device="/dev/does-not-exist",
                       transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    st = asyncio.run(cam.refresh())
    assert st.state == "UNAVAILABLE" and "not present" in st.message and st.label == "USB WEBCAM (FALLBACK)"
