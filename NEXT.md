# Next

## Start here

- Package scaffold, canonical schema, kit adapter and config files are in place. No mode is registered yet, so `python -m kalis`
  exits with code 2 for every `MODE`.
- `config/kit-map.json` is an assumed message shape (`"assumed": true`). Replace the paths once 5 to 10 real starter-kit messages
  are read; set `assumed` to `false`.
- `config/kalis.json` `kafka.team_prefix` is empty until the Condense Kafka login arrives.
- Next slice: `MODE=inject` with the fallback generator and `config/geofences.geojson`.
