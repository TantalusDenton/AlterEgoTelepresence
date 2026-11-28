import math

from state import Location


def distance_m(a: Location, b: Location) -> float:
    radius_m = 6371000.0
    lat1 = math.radians(a.lat)
    lat2 = math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    x = dlon * math.cos((lat1 + lat2) * 0.5)
    y = dlat
    return math.hypot(x, y) * radius_m


def step_toward(current: Location, target: Location, speed_mps: float, dt_s: float) -> Location:
    if speed_mps <= 0 or dt_s <= 0:
        return current
    dist = distance_m(current, target)
    if dist <= 0.0001:
        return target
    step = speed_mps * dt_s
    ratio = min(1.0, step / dist)
    return Location(
        lat=current.lat + (target.lat - current.lat) * ratio,
        lon=current.lon + (target.lon - current.lon) * ratio,
        alt_m=current.alt_m + (target.alt_m - current.alt_m) * ratio,
    )


def nearest(current: Location, candidates: list[Location]) -> Location | None:
    if not candidates:
        return None
    best = candidates[0]
    best_dist = distance_m(current, best)
    for candidate in candidates[1:]:
        dist = distance_m(current, candidate)
        if dist < best_dist:
            best = candidate
            best_dist = dist
    return best
