# Mission Spec

Legacy simulation/future adapter design only. No mission engine is connected to
the Mini 4K in this MVP; all real flight control remains with the physical pilot.
See [the current architecture](ARCHITECTURE.md).

Mission files are JSON with a list of steps. Each step has a `type` and optional
parameters. The Pi agent loads missions from a local JSON file or a mission id
mapped to storage.

## Example
```json
{
  "mission_id": "sample-001",
  "name": "Photo run",
  "steps": [
    { "type": "takeoff", "alt_m": 20 },
    { "type": "goto", "lat": 37.4219, "lon": -122.0840, "alt_m": 20 },
    { "type": "photo", "count": 10 },
    { "type": "return_home" },
    { "type": "land" }
  ]
}
```

## Step types
- `takeoff`: `alt_m`
- `goto`: `lat`, `lon`, `alt_m`
- `photo`: `count`
- `return_home`: no args
- `dock`: no args (return to charging nest)
- `land`: no args
