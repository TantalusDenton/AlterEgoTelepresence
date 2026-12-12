from alterego_station.config import Calibration, TeleopConfig
from alterego_station.coords import (bed_world_y, machine_in_limits, machine_to_tip_bed,
                                     operator_to_machine_velocity, pose, shape_axis, tip_bed_to_machine,
                                     limit_velocity_at_bounds)


def test_joystick_maps_to_machine_axes():
    cfg = TeleopConfig()
    vx, vy, vz = operator_to_machine_velocity((1.0, 0, 0), False, cfg, True)
    assert vx == cfg.max_speed_mm_s[0] and vy == 0 and vz == 0
    vx, vy, vz = operator_to_machine_velocity((0, 0, -1.0), False, cfg, True)
    assert vz == -cfg.max_speed_mm_s[2] and vx == 0
    vx, vy, vz = operator_to_machine_velocity((0, 1.0, 0), False, cfg, True)
    assert vy == cfg.max_speed_mm_s[1]


def test_stick_forward_moves_gripper_deeper_and_bed_toward_operator():
    """Y on a bed-slinger: the gripper moves deeper relative to objects while the bed itself
    moves the opposite way (toward the operator) in the world frame."""
    cfg, cal = TeleopConfig(), Calibration()
    _, vy, _ = operator_to_machine_velocity((0, 1.0, 0), False, cfg, True)
    before, after = (100.0, 100.0, 50.0), (100.0, 100.0 + vy * 0.1, 50.0)
    tip_before, tip_after = machine_to_tip_bed(before, cal)[1], machine_to_tip_bed(after, cal)[1]
    assert tip_after > tip_before                           # deeper over the bed / objects
    assert bed_world_y(after[1]) < bed_world_y(before[1])   # bed travels toward the operator
    assert pose(after, cal).carriage_world[1] == 0.0        # carriage never moves in world Y


def test_axis_sign_config_inverts_for_other_camera_placements():
    cfg = TeleopConfig(sign_y=-1)
    _, vy, _ = operator_to_machine_velocity((0, 1.0, 0), False, cfg, True)
    assert vy < 0


def test_precision_and_commissioning_caps():
    cfg = TeleopConfig()
    fast = operator_to_machine_velocity((1, 0, 0), False, cfg, True)[0]
    slow = operator_to_machine_velocity((1, 0, 0), True, cfg, True)[0]
    assert abs(slow - fast * cfg.precision_factor) < 1e-9
    uncal = operator_to_machine_velocity((1, 0, 0), False, cfg, False)[0]
    assert uncal == cfg.commissioning_speed_mm_s


def test_deadzone_and_nan():
    assert shape_axis(0.05, 0.12) == 0.0
    assert shape_axis(float("nan"), 0.12) == 0.0
    assert shape_axis(1.0, 0.12) == 1.0
    assert shape_axis(-1.0, 0.12) == -1.0


def test_tip_transform_roundtrip_and_limits():
    cal = Calibration(tip_offset=(5.0, -3.0, -40.0), min_tip_z=2.0)
    tip = machine_to_tip_bed((10, 20, 50), cal)
    assert tip == (15.0, 17.0, 10.0)
    assert tip_bed_to_machine(tip, cal) == (10.0, 20.0, 50.0)
    assert machine_in_limits((10, 20, 50), cal)[0]
    ok, why = machine_in_limits((10, 20, 41), cal)     # tip at 1 mm < min 2 mm
    assert not ok and "tip" in why
    ok, why = machine_in_limits((300, 20, 50), cal)
    assert not ok and "x=" in why


def test_velocity_zeroed_at_soft_limit():
    cal = Calibration()
    v = limit_velocity_at_bounds((cal.x.max, 50, 100), (10, 5, 0), cal)
    assert v == (0.0, 5, 0)
