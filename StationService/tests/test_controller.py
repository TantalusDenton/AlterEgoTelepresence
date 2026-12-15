"""Safety behaviour of the Station controller with simulated hardware (no devices)."""


def moved(a, b, eps=1e-6):
    return any(abs(x - y) > eps for x, y in zip(a, b))


def settle(rig, ticks=10):
    rig.tick(n=ticks)


def test_simulated_station_runs_without_hardware(rig):
    rig.acquire()
    rig.tick()
    t = rig.ctl.telemetry(rig.sid)
    assert t["simulation"] and t["camera"]["simulated"] and t["camera"]["label"] == "SIMULATED CAMERA"
    assert t["state"] == "ONLINE"              # connected but not homed
    rig.home()
    rig.hold(vx=1.0, ticks=10)
    assert rig.pos[0] > 0.5
    assert rig.ctl.telemetry(rig.sid)["state"] == "READY"


def test_unhomed_axes_reject_movement(rig):
    rig.acquire()
    start = rig.pos
    rig.hold(vx=1.0, ticks=10)
    assert not moved(start, rig.pos)
    assert "NOT_HOMED" in rig.ctl.gate_reasons
    ack = rig.send("station.move_to", frame="machine", x=10, y=10, z=50)
    assert not ack["ok"] and ack["error"] == "NOT_HOMED"


def test_homing_requires_lease_and_confirmation(rig):
    ack = rig.send("station.home", confirm_clear=True)
    assert ack["error"] == "NO_LEASE"
    rig.acquire()
    assert rig.send("station.home")["error"] == "CONFIRM_REQUIRED"


def test_soft_limits_reject_out_of_range_targets(rig):
    rig.acquire(); rig.home()
    lim = rig.ctl.cal
    ack = rig.send("station.move_to", frame="machine", x=lim.x.max + 1, y=10, z=50)
    assert not ack["ok"] and ack["error"] == "OUT_OF_RANGE"
    # A bed-frame target whose tip would go below the minimum height above the bed.
    ack = rig.send("station.move_to", frame="bed", x=50, y=50, z=0.5)
    assert not ack["ok"] and ack["error"] == "OUT_OF_RANGE"
    ack = rig.send("station.jog", dx=0, dy=0, dz=-100)
    assert not ack["ok"]


def test_streamed_motion_is_clamped_at_soft_limits(rig):
    rig.acquire(); rig.home()
    rig.hold(vx=-1.0, ticks=40)
    assert rig.pos[0] >= rig.ctl.cal.x.min - 1e-6


def test_absolute_move_requires_deadman_stream(rig):
    rig.acquire(); rig.home()
    assert rig.send("station.move_to", frame="machine", x=30, y=20, z=60)["ok"]
    start = rig.pos
    rig.tick(n=10)                         # no dead-man stream: nothing moves
    assert not moved(start, rig.pos)
    rig.hold(ticks=200)                    # dead-man held, sticks centred (10 mm/s goto)
    assert abs(rig.pos[0] - 30) < 0.1 and abs(rig.pos[2] - 60) < 0.1


def test_releasing_deadman_stops_movement(rig):
    rig.acquire(); rig.home()
    rig.hold(vx=1.0, ticks=10)
    rig.hold(vx=1.0, deadman=False, ticks=5)   # residual lookahead drains
    stopped_at = rig.pos
    rig.hold(vx=1.0, deadman=False, ticks=20)
    assert not moved(stopped_at, rig.pos)
    assert "DEADMAN" in rig.ctl.gate_reasons


def test_releasing_joysticks_stops_movement(rig):
    rig.acquire(); rig.home()
    rig.hold(vy=1.0, ticks=10)
    rig.hold(ticks=5)
    stopped_at = rig.pos
    rig.hold(ticks=20)
    assert not moved(stopped_at, rig.pos)


def test_residual_motion_after_stop_is_bounded(rig):
    rig.acquire(); rig.home()
    rig.hold(vx=1.0, ticks=15)
    at_release = rig.pos
    rig.tick(n=20)                          # commands stop arriving entirely
    overrun = rig.pos[0] - at_release[0]
    t = rig.cfg.teleop
    # Worst case (link lost mid-stroke): command TTL + lookahead + one segment.
    bound = t.max_speed_mm_s[0] * (t.command_timeout_ms / 1000 + t.max_lead_s + t.segment_s) + 1e-6
    assert 0 <= overrun <= bound


def test_network_interruption_stops_motion_locally(rig):
    rig.acquire(); rig.home()
    rig.hold(vx=1.0, ticks=10)
    rig.tick(n=12)                          # command TTL + lookahead drain
    halted = rig.pos
    rig.tick(n=30)                          # no messages: client silent
    assert not moved(halted, rig.pos)
    assert "COMMAND_STALE" in rig.ctl.gate_reasons and "CLIENT_STALE" in rig.ctl.gate_reasons
    rig.tick(dt=0.5, n=8)                   # beyond lease timeout
    assert rig.ctl.lease is None


def test_no_stale_command_replay_after_reconnect(rig):
    rig.acquire(); rig.home()
    rig.send("station.set_velocity", vx=1.0, deadman=True, ttl_ms=250)
    rig.tick(dt=0.5)                        # command expired before it could run long
    start = rig.pos
    rig.tick(n=10)
    assert not moved(start, rig.pos)
    # Out-of-order (older) sequence numbers are rejected rather than applied.
    ack = rig.run(rig.ctl.handle(rig.sid, {"v": 1, "type": "station.set_velocity", "seq": 1,
                                           "lease_id": rig.lease, "vx": 1, "deadman": True}))
    assert not ack["ok"] and ack["error"] == "OUT_OF_ORDER"


def test_camera_expiry_disables_manipulation_until_fresh_view(rig):
    rig.acquire(); rig.home()
    rig.camera.expired = True
    rig.tick()
    start = rig.pos
    rig.hold(vx=1.0, ticks=10)
    assert not moved(start, rig.pos)
    assert "CAMERA_UNAVAILABLE" in rig.ctl.gate_reasons
    assert rig.ctl.telemetry(rig.sid)["state"] == "CAMERA_UNAVAILABLE"
    rig.camera.expired = False
    rig.hold(vx=1.0, video_fresh=False, video_age_ms=5000, ticks=5)   # server camera back, client not yet
    assert not moved(start, rig.pos)
    assert "CLIENT_VIDEO_STALE" in rig.ctl.gate_reasons
    rig.hold(vx=1.0, ticks=10)
    assert moved(start, rig.pos)


def test_alternate_validated_camera_allows_motion(rig):
    rig.acquire(); rig.home()
    rig.cfg.camera_host.alternate_validated = True
    rig.camera.expired = True
    start = rig.pos
    rig.hold(vx=1.0, ticks=10)
    assert moved(start, rig.pos)


def test_trigger_opens_and_closes_gripper(rig):
    rig.acquire()
    rig.send("station.gripper.set", closed=1.0)
    rig.hold(ticks=40)
    assert rig.gripper.state.position > 0.95
    assert rig.ctl.telemetry(rig.sid)["gripper"]["opening_pct"] < 5
    rig.send("station.gripper.set", closed=0.0)
    rig.hold(ticks=40)
    assert rig.gripper.state.position < 0.05


def test_gripper_frozen_without_deadman(rig):
    rig.acquire()
    rig.send("station.gripper.set", closed=1.0)
    rig.hold(ticks=10)
    rig.hold(deadman=False, ticks=1)
    held = rig.gripper.state.position
    rig.send("station.gripper.set", closed=0.0)
    rig.hold(deadman=False, ticks=20)
    assert abs(rig.gripper.state.position - held) < 1e-6   # held object is not dropped


def test_emergency_stop_latches(rig):
    rig.acquire(); rig.home()
    rig.hold(vx=1.0, ticks=5)
    assert rig.send("station.estop", reason="test")["ok"]
    rig.tick()
    at = rig.pos
    rig.hold(vx=1.0, ticks=20)
    assert not moved(at, rig.pos)
    t = rig.ctl.telemetry(rig.sid)
    assert t["estop"]["latched"] and t["state"] == "FAULT" and "ESTOP" in t["gate"]
    assert rig.send("station.home", confirm_clear=True)["error"] == "ESTOP_LATCHED"
    # Reset requires the dead-man released and explicit confirmation.
    assert rig.send("station.reset_estop", confirm=True)["error"] == "DEADMAN_HELD"
    rig.hold(deadman=False, ticks=1)
    rig.clock.advance(1.1)
    assert rig.send("station.reset_estop")["error"] == "CONFIRM_REQUIRED"
    assert rig.send("station.reset_estop", confirm=True)["ok"]
    rig.tick()
    assert not rig.motion.state.homed       # homing must be redone after an E-stop
    rig.hold(vx=1.0, ticks=5)
    assert "NOT_HOMED" in rig.ctl.gate_reasons


def test_single_operator_lease(rig):
    rig.acquire()
    other = rig.ctl.open_session("intruder").session_id
    ack = rig.run(rig.ctl.handle(other, {"v": 1, "type": "station.acquire_control", "id": "x1"}))
    assert not ack["ok"] and ack["error"] == "LEASE_HELD"
    ack = rig.run(rig.ctl.handle(other, {"v": 1, "type": "station.set_velocity", "vx": 1, "deadman": True}))
    assert ack["error"] == "NO_LEASE"
    # Any client may request a stop.
    assert rig.run(rig.ctl.handle(other, {"v": 1, "type": "station.stop"}))["ok"]


def test_release_control_stops_and_frees_lease(rig):
    """Switching the VR app back to the drone sends release_control."""
    rig.acquire(); rig.home()
    rig.hold(vx=1.0, ticks=10)
    assert rig.send("station.release_control")["ok"]
    assert rig.ctl.lease is None
    rig.tick(n=5)
    at = rig.pos
    ack = rig.send("station.set_velocity", vx=1.0, deadman=True)
    assert not ack["ok"]
    rig.tick(n=10)
    assert not moved(at, rig.pos)


def test_disconnect_releases_lease(rig):
    rig.acquire()
    rig.run(rig.ctl.close_session(rig.sid))
    assert rig.ctl.lease is None


def test_duplicate_command_ids_are_idempotent(rig):
    rig.acquire()
    msg = {"v": 1, "type": "station.home", "id": "same", "lease_id": rig.lease, "confirm_clear": True}
    first = rig.run(rig.ctl.handle(rig.sid, msg))
    second = rig.run(rig.ctl.handle(rig.sid, msg))
    assert first["ok"] and second.get("duplicate")


def test_gripper_disconnect_and_saturation_reported(rig):
    rig.acquire()
    rig.gripper.saturate = True
    rig.tick()
    t = rig.ctl.telemetry(rig.sid)
    assert t["force"]["saturated"] and not t["health"]["force_sensor"]["ok"]
    assert t["health"]["force_sensor"]["state"] == "saturated"
    rig.gripper.state.connected = False
    rig.tick()
    t = rig.ctl.telemetry(rig.sid)
    assert not t["health"]["arduino"]["ok"]
    rig.send("station.gripper.set", closed=1.0)
    rig.hold(ticks=3)
    assert "GRIPPER_FAULT" in rig.ctl.compute_gate(rig.clock())[1]


def test_motion_controller_disconnect_stops_and_reports(rig):
    rig.acquire(); rig.home()
    rig.motion.connected = False
    rig.hold(vx=1.0, ticks=3)
    assert "MOTION_FAULT" in rig.ctl.gate_reasons
    assert rig.ctl.telemetry(rig.sid)["state"] == "OFFLINE"


def test_uncalibrated_station_runs_in_commissioning_speed(make_rig):
    rig = make_rig(validated=False)
    rig.acquire(); rig.home()
    x0 = rig.pos[0]
    rig.hold(vx=1.0, ticks=25)
    speed = (rig.pos[0] - x0) / (25 * 0.04)
    assert speed <= rig.cfg.teleop.commissioning_speed_mm_s * 1.05


def test_no_motion_and_no_homing_on_startup(rig):
    start = rig.pos
    rig.tick(n=20)
    assert not moved(start, rig.pos) and rig.motion.homed_axes == "" and rig.ctl.homing_task is None
