# Average-speed sections in Poland (odcinkowy pomiar prędkości)

[`poland.txt`](poland.txt) lists the sections of road in Poland where the average speed is measured, one
line per section and direction. A job rebuilds it from OpenStreetMap every Monday.

It is approximate and comes without any warranty. What counts on the road is the sign.

## Format

Lines starting with `#` are comments; the second line starts with the date of the data, and the last one
is `# end`, so a list that was cut off can be told from a whole one. The others have six fields separated
by `;`:

| Field | Meaning |
|---|---|
| `id` | OpenStreetMap relation; 0 when the section was added by hand |
| `ref` | the road and the device number, or the road and place for a section added by hand |
| `limit` | km/h for passenger cars |
| `length` | metres along the road |
| `approx` | `1`: only the two ends are known, so `line` is not the road; use `length` |
| `line` | `lat,lon` points from the start to the end of the section |

## Where it comes from

- OpenStreetMap relations `type=enforcement` + `enforcement=average_speed`. A new section appears here
  after somebody has mapped it. **A mistake is best corrected in OpenStreetMap**; the next list has it.
- [`corrections.json`](corrections.json): what a comparison with the public register of the devices, as of
  2026-10-19, showed to be missing or gone. When OpenStreetMap gets one of the sections added there by
  hand, the entry has to go.

Known difference: S52 Kraków/Zielonki has 100 km/h in OpenStreetMap and 80 in the register.

## Rebuilding by hand

```sh
curl -fsS -A average-speed-section-list --data-urlencode data@query.overpassql -o overpass.json https://overpass-api.de/api/interpreter
python3 build.py overpass.json corrections.json poland.txt
python3 -m unittest   # the tests of the script
```

The list is not touched when the answer is broken or lacks more than a tenth of the sections.

## Licence

`poland.txt` is made from OpenStreetMap: © OpenStreetMap contributors,
[Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Whoever uses it has to give
this credit and to keep the list under the same licence.
