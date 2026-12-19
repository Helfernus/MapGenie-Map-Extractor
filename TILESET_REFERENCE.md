# MapGenie Tile Reference

Snapshot of the tile analysis for the tested maps below. Tile URLs use the base `https://tiles.mapgenie.io/games/` followed by the listed pattern. `{z}`, `{x}` and `{y}` are zoom and tile coordinates. **Verified max** is the highest zoom that the live probe could download; it may be lower than the advertised maximum.

| Map | Layer | Advertised zoom | Verified max | Bounds (x, y) | Format | URL pattern |
|---|---|---:|---:|---|---|---|
| Red Dead Redemption 2 - Ambarino, New Hanover, West Elizabeth, Lemoyne & New Austin (`rdr2/rdr2`) | Default | 2–8 | 7 | 0–255, 0–185 | JPG | `rdr2/world/atlas-v1/{z}/{x}/{y}.jpg` |
|  | Detailed | 2–8 | 7 | 0–255, 0–185 | JPG | `rdr2/world/atlas-dark-v1/{z}/{x}/{y}.jpg` |
| GTA III — Liberty City (`grand-theft-auto-3/liberty-city`) | Atlas | 8–14 | 14 | 8128–8191, 8128–8191 | PNG | `grand-theft-auto-3/liberty-city/atlas-v2/{z}/{x}/{y}.png` |
|  | Classic | 8–14 | 14 | 8128–8191, 8128–8191 | PNG | `grand-theft-auto-3/liberty-city/classic-v1/{z}/{x}/{y}.png` |
|  | Radar | 8–14 | 14 | 8128–8191, 8128–8191 | PNG | `grand-theft-auto-3/liberty-city/radar-v2/{z}/{x}/{y}.png` |
| Vice City (`grand-theft-auto-vice-city/vice-city`) | Radar | 9–13 | 13 | 4064–4095, 4064–4095 | PNG | `grand-theft-auto-vice-city/vice-city/radar-v1/{z}/{x}/{y}.png` |
|  | Atlas | 9–13 | 13 | 4064–4095, 4064–4095 | PNG | `grand-theft-auto-vice-city/vice-city/atlas-v1/{z}/{x}/{y}.png` |
|  | Classic | 9–13 | 13 | 4064–4095, 4064–4095 | PNG | `grand-theft-auto-vice-city/vice-city/classic-v1/{z}/{x}/{y}.png` |
| San Andreas (`grand-theft-auto-san-andreas/san-andreas`) | Atlas | 9–15 | 14 | 16256–16383, 16256–16383 | PNG | `grand-theft-auto-san-andreas/san-andreas/atlas-v1/{z}/{x}/{y}.png` |
|  | Satellite | 9–15 | 14 | 16256–16383, 16256–16383 | JPG | `grand-theft-auto-san-andreas/san-andreas/satellite-v1/{z}/{x}/{y}.jpg` |
| GTA IV — Liberty City (`grand-theft-auto-4/liberty-city`) | Map Menu | 8–17 | 17 | 65024–65535, 65024–65535 | JPG | `grand-theft-auto-4/liberty-city/map-menu-v2/{z}/{y}/{x}.jpg` |
|  | Satellite | 8–17 | 17 | 65024–65535, 65024–65535 | JPG | `grand-theft-auto-4/liberty-city/satellite-v3/{z}/{y}/{x}.jpg` |
| GTA V — Los Santos (`grand-theft-auto-5/los-santos`) | Atlas | 11–15 | 15 | 16256–16298, 16256–16298 | PNG | `gta5/los-santos/atlas-converted/{z}/{x}/{y}.png` |
|  | Satellite | 11–15 | 15 | 16256–16298, 16256–16298 | PNG | `gta5/los-santos/satellite-converted/{z}/{x}/{y}.png` |
|  | Road | 11–15 | 15 | 16256–16298, 16256–16298 | PNG | `gta5/los-santos/road-converted/{z}/{x}/{y}.png` |
|  | UV | 11–15 | 15 | 16256–16298, 16256–16298 | JPG | `gta5/los-santos/uv-converted/{z}/{x}/{y}.jpg` |
| GTA VI — Leonida (`grand-theft-auto-6/leonida`) | Day | 8–17 | 16 | 65024–65535, 65024–65535 | JPG | `grand-theft-auto-6/leonida/day-v2/{z}/{y}/{x}.jpg` |
|  | Night | 8–16 | 16 | 32512–32767, 32512–32767 | JPG | `grand-theft-auto-6/leonida/night-v3/{z}/{y}/{x}.jpg` |
| Red Dead Redemption - New Austin, West Elizabeth & Nuevo Paraiso (`red-dead-redemption/world`) | Default | 9-15 | 15 | 16256-16383, 16256-16383 |JPG | `red-dead-redemption/world/default-v1/{z}/{x}/{y}.jpg` |

## Reference notes

- Source pages: [RDR2](https://rdr2map.com/), [GTA III](https://mapgenie.io/grand-theft-auto-3/maps/liberty-city), [Vice City](https://mapgenie.io/grand-theft-auto-vice-city/maps/vice-city), [San Andreas](https://mapgenie.io/grand-theft-auto-san-andreas/maps/san-andreas), [GTA IV](https://mapgenie.io/grand-theft-auto-4/maps/liberty-city), [GTA V](https://mapgenie.io/grand-theft-auto-5/maps/los-santos), [GTA VI](https://mapgenie.io/grand-theft-auto-6/maps/leonida), [RDR](https://mapgenie.io/red-dead-redemption/maps/world).
- The reported tile counts describe the rectangular x/y bounds: RDR2 47,616; GTA III 4,096 per layer; Vice City 1,024 per layer; San Andreas 16,384 per layer; GTA IV 262,144 per layer; GTA V 1,849 per layer; Leonida Day 262,144 and Night 65,536. These are bounds counts, not a guarantee every tile exists at every zoom.
- Probe results rejected RDR2 zoom 8, San Andreas zoom 15 and Leonida Day zoom 17. For these layers, use the verified max as the practical zoom ceiling for this analysis snapshot.
- Coordinate order matters: most patterns use `{z}/{x}/{y}`; GTA IV and Leonida use `{z}/{y}/{x}`.
- This is a point-in-time reference; re-run Analyze/`--inspect` before relying on availability, as tile hosts may change.
