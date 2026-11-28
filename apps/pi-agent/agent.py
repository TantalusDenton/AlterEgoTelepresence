import math
import time
from typing import Any, Dict, Optional

from config import Settings
from control.base import ControlInterface
from control.sim_control import SimControl
from missions import Mission, MissionStep
from navigation import distance_m, nearest, step_toward
from state import Location, MissionSummary, Status
from vision import VisionSystem


class Agent:
    def __init__(
        self,
        settings: Settings,
        mission: Optional[Mission] = None,
        control: Optional[ControlInterface] = None,
    ) -> None:
        self.settings = settings
        self.location = Location(
            lat=settings.home.lat,
            lon=settings.home.lon,
            alt_m=settings.home.alt_m,
        )
        self.control = control or SimControl()
        self.in_air = False
        self.mode = "manual"
        self.battery_pct = 100.0
        self.temperature_c = 40.0
        self.flight_hours = 0.0
        self.maintenance_due = False
        self.mission = mission
        self._issued_step_index = -1
        self.target: Optional[Location] = None
        self.hold_until = 0.0
        self.manual_velocity: Optional[Dict[str, float]] = None
        self.vision = VisionSystem()
        self.last_objects: list[dict] = []
        self.link = self.control.link_status()

    def apply_command(self, command: Dict[str, Any]) -> None:
        name = command.get("name")
        args = command.get("args", {})
        if name == "mode":
            mode = args.get("mode")
            if mode:
                self.mode = mode
                if mode == "dock":
                    self.target = self.settings.nest
                    self._send_goto(self.target)
                elif mode == "service":
                    facility = nearest(self.location, self.settings.service_facilities)
                    if facility:
                        self.target = facility
                        self._send_goto(self.target)
        elif name == "takeoff":
            self.in_air = True
            self.target = Location(self.location.lat, self.location.lon, 10.0)
        elif name == "land":
            self.target = Location(self.location.lat, self.location.lon, 0.0)
        elif name == "hold":
            duration = float(args.get("duration_s", 0))
            self.hold_until = time.time() + duration
        elif name == "goto":
            self.target = Location(
                lat=float(args.get("lat", self.location.lat)),
                lon=float(args.get("lon", self.location.lon)),
                alt_m=float(args.get("alt_m", self.location.alt_m)),
            )
        elif name == "velocity":
            self.manual_velocity = {
                "vx": float(args.get("vx", 0.0)),
                "vy": float(args.get("vy", 0.0)),
                "vz": float(args.get("vz", 0.0)),
                "yaw_rate": float(args.get("yaw_rate", 0.0)),
            }
        elif name == "mission/start":
            if self.mission:
                self.mission.status = "running"
                self.mode = "mission"
        elif name == "mission/cancel":
            if self.mission:
                self.mission.status = "cancelled"
            self.mode = "manual"
            self.target = None
        self._forward_command(name, args)

    def tick(self, dt_s: float) -> Dict[str, Any]:
        self._update_resources(dt_s)
        self._update_mode()
        self._apply_manual_velocity(dt_s)
        self._run_mission()
        self._move_toward_target(dt_s)
        self._update_vision()
        self._refresh_link()
        return self.telemetry_snapshot()

    def telemetry_snapshot(self) -> Dict[str, Any]:
        mission_summary = MissionSummary(
            mission_id=self.mission.mission_id if self.mission else "none",
            step=self.mission.current_index if self.mission else 0,
            total_steps=len(self.mission.steps) if self.mission else 0,
            status=self.mission.status if self.mission else "idle",
        )
        status = Status(
            mode=self.mode,
            battery_pct=round(self.battery_pct, 1),
            link=self.link,
            in_air=self.in_air,
        )
        return {
            "location": self.location.to_dict(),
            "temperature": {"c": round(self.temperature_c, 1), "source": "pi_cpu"},
            "maintenance": {
                "flight_hours": round(self.flight_hours, 2),
                "due": self.maintenance_due,
                "next_service_in_h": max(0.0, self.settings.maintenance_interval_h - self.flight_hours),
            },
            "vision": {"items": self.last_objects},
            "mission_summary": mission_summary.to_dict(),
            "status": status.to_dict(),
        }

    def _update_resources(self, dt_s: float) -> None:
        if self.in_air:
            self.flight_hours += dt_s / 3600.0
        self.maintenance_due = self.flight_hours >= self.settings.maintenance_interval_h
        dt_min = dt_s / 60.0
        drain_rate = 1.2 if self.in_air else 0.2
        self.battery_pct -= drain_rate * dt_min
        self.battery_pct += self.settings.solar_charge_pct_per_min * dt_min
        self.battery_pct = max(0.0, min(100.0, self.battery_pct))
        self.temperature_c += (0.1 if self.in_air else -0.05) * dt_min

    def _update_mode(self) -> None:
        prev_mode = self.mode
        if self.battery_pct <= self.settings.low_battery_pct and self.mode != "manual":
            self.mode = "dock"
            self.target = self.settings.nest
        elif self.maintenance_due and self.mode not in ("manual", "dock"):
            facility = nearest(self.location, self.settings.service_facilities)
            if facility:
                self.mode = "service"
                self.target = facility

        if self.mode != prev_mode and self.mode in ("dock", "service") and self.target:
            self._send_goto(self.target)

        if self.hold_until and time.time() < self.hold_until:
            self.target = None

    def _apply_manual_velocity(self, dt_s: float) -> None:
        if self.mode != "manual" or not self.manual_velocity:
            return
        vx = self.manual_velocity.get("vx", 0.0)
        vy = self.manual_velocity.get("vy", 0.0)
        vz = self.manual_velocity.get("vz", 0.0)
        meters_per_deg_lat = 111_320.0
        meters_per_deg_lon = meters_per_deg_lat * math.cos(math.radians(self.location.lat))
        self.location = Location(
            lat=self.location.lat + (vy * dt_s) / meters_per_deg_lat,
            lon=self.location.lon + (vx * dt_s) / meters_per_deg_lon,
            alt_m=max(0.0, self.location.alt_m + vz * dt_s),
        )
        self.in_air = self.location.alt_m > 0.5
        self.manual_velocity = None

    def _run_mission(self) -> None:
        if not self.mission or self.mode != "mission":
            return
        if self.mission.status in ("complete", "cancelled"):
            return
        if self.mission.status == "idle":
            self.mission.status = "running"
        step = self.mission.current_step()
        if not step:
            return
        if self.mission.current_index != self._issued_step_index:
            self._issued_step_index = self.mission.current_index
            self._issue_mission_command(step)
        if step.type == "takeoff":
            target_alt = step.alt_m if step.alt_m is not None else 10.0
            self.in_air = True
            self.target = Location(self.location.lat, self.location.lon, target_alt)
            if abs(self.location.alt_m - target_alt) < 0.5:
                self.mission.advance()
        elif step.type == "goto":
            if step.lat is None or step.lon is None:
                self.mission.advance()
                return
            target_alt = step.alt_m if step.alt_m is not None else self.location.alt_m
            self.target = Location(step.lat, step.lon, target_alt)
            if distance_m(self.location, self.target) <= self.settings.arrival_radius_m:
                self.mission.advance()
        elif step.type == "photo":
            target_count = step.count if step.count is not None else 1
            self.mission.photos_taken += 1
            if self.mission.photos_taken >= target_count:
                self.mission.photos_taken = 0
                self.mission.advance()
        elif step.type == "return_home":
            self.target = self.settings.home
            if distance_m(self.location, self.settings.home) <= self.settings.arrival_radius_m:
                self.mission.advance()
        elif step.type == "dock":
            self.target = self.settings.nest
            if distance_m(self.location, self.settings.nest) <= self.settings.arrival_radius_m:
                self.mission.advance()
        elif step.type == "land":
            self.target = Location(self.location.lat, self.location.lon, 0.0)
            if self.location.alt_m <= 0.2:
                self.in_air = False
                self.mission.advance()
        else:
            self.mission.advance()

    def _move_toward_target(self, dt_s: float) -> None:
        if not self.target:
            return
        self.location = step_toward(
            self.location,
            self.target,
            speed_mps=self.settings.cruise_speed_mps,
            dt_s=dt_s,
        )
        self.in_air = self.location.alt_m > 0.5

    def _update_vision(self) -> None:
        detections = self.vision.detect()
        if detections:
            self.last_objects = detections

    def _forward_command(self, name: Optional[str], args: Dict[str, Any]) -> None:
        if not name or name not in ("takeoff", "land", "hold", "goto", "velocity"):
            return
        payload = dict(args)
        if name == "takeoff":
            payload.setdefault("arm", True)
        if name == "land":
            payload.setdefault("reason", "manual")
        self.control.send_command(name, payload)
        self._refresh_link()

    def _issue_mission_command(self, step: MissionStep) -> None:
        if step.type == "takeoff":
            target_alt = step.alt_m if step.alt_m is not None else 10.0
            self.control.send_command("takeoff", {"arm": True, "alt_m": target_alt})
            self._refresh_link()
        elif step.type == "goto":
            if step.lat is None or step.lon is None:
                return
            target_alt = step.alt_m if step.alt_m is not None else self.location.alt_m
            self._send_goto(Location(step.lat, step.lon, target_alt))
        elif step.type == "return_home":
            self._send_goto(self.settings.home)
        elif step.type == "dock":
            self._send_goto(self.settings.nest)
        elif step.type == "land":
            self.control.send_command("land", {"reason": "mission"})
            self._refresh_link()

    def _send_goto(self, location: Location) -> None:
        payload = {"lat": location.lat, "lon": location.lon, "alt_m": location.alt_m}
        self.control.send_command("goto", payload)
        self._refresh_link()

    def _refresh_link(self) -> None:
        self.link = self.control.link_status()
