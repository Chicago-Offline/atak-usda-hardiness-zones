# atak-usda-hardiness-zones

**USDA Plant Hardiness Zone Map (2023 revision) as a toggleable ATAK vector KMZ overlay, plus the reproducible builder and verifier that produced it.**

Drop `usda-hardiness-zones-2023.kmz` into `/sdcard/atak/overlays/` and it appears in
**Overlay Manager → Overlays** as 19 independently toggleable half-zone folders.

![All 19 half-zones over the contiguous US, ATAK 5.8](docs/conus-overview.jpg)

**Download:** [latest release](https://github.com/Chicago-Offline/atak-usda-hardiness-zones/releases/latest) — raw KMZ or ATAK data package.
Direct KMZ mirror: <https://chicagooffline.com/downloads/usda-hardiness-zones-2023.kmz>

| | |
|---|---|
| Model | USDA Plant Hardiness Zone Map, 2023 revision — PRISM Climate Group, Oregon State University, for USDA-ARS. 1991–2020 normals of annual extreme minimum winter temperature |
| Coverage | **Contiguous US only**, half zones 3a–12a. Alaska, Hawaii and Puerto Rico are a separate upstream raster and are **not** in this file |
| Source data | `phzm_us_zones_shp_2023`, vectorised, served from [this ArcGIS Online FeatureServer](https://services1.arcgis.com/rKbpcgHXWYYaP4pQ/arcgis/rest/services/phzm_us_zones_shp_2023_view/FeatureServer/0) (vector conversion credited to Lois de Vries) |
| Size | 1,315,043 B (KMZ) · 1,315,737 B (data package) |
| sha256 | `c09af2ae93dce3f3c684f5d1327e818af1a73789382b8b106bdea855af63b956` |
| Contents | 19 Placemarks (one per half zone), each a `<MultiGeometry>`: 5,370 polygons, 2,104 holes, 325,525 vertices |

## Build

```sh
python3 build_hardiness_kml.py     # caches ~84 MB of zone GeoJSON into src/phzm2023/
python3 verify_hardiness_kmz.py    # geometry audit + 14 city probes vs the live service
python3 build_datapackage.py       # wraps the KMZ as an ATAK data package .zip
python3 diagnose_holes.py          # holes that nothing fills -> white dots on device
```

No third-party Python packages. The zip entry timestamp is pinned, so the build is
**byte-reproducible** — a rebuild lands on `c09af2ae…` exactly.

## Zones

Fill colours are the **official USDA renderer RGB**, read from the service's
`drawingInfo` rather than eyeballed. Fill `0x66` alpha (~40%), outline `0x99` same hue.

| Zone | °F | Zone | °F | Zone | °F |
|---|---|---|---|---|---|
| 3a | −40…−35 | 6a | −10…−5 | 9a | 20…25 |
| 3b | −35…−30 | 6b | −5…0 | 9b | 25…30 |
| 4a | −30…−25 | 7a | 0…5 | 10a | 30…35 |
| 4b | −25…−20 | 7b | 5…10 | 10b | 35…40 |
| 5a | −20…−15 | 8a | 10…15 | 11a | 40…45 |
| 5b | −15…−10 | 8b | 15…20 | 11b | 45…50 |
| | | | | 12a | 50…55 |

Zones 3a and 4a carry near-identical RGB in the USDA ramp. That is upstream, not a
build bug.

## Two things that will bite you if you rebuild this yourself

**1. The service returns every ring flattened, with Esri winding.** Holes arrive as
sibling rings in the same MultiPolygon, not as `innerBoundaryIs`, and clockwise means
*outer* while counter-clockwise means *hole* — the opposite of RFC 7946. The builder
re-nests holes into their smallest containing shell (`orphan_holes` is 0 for all 19
zones). Skip that and every zone's interior holes render as solid fill.

**2. Simplification tolerance must exceed the 800 m source pixel.** These polygons are
vectorised from a raster, so the boundaries are staircases with ~0.0096° steps. A
Douglas-Peucker tolerance *below* that preserves every corner: at `TOL = 0.004` the
output was 1.11 M vertices / 3.2 MB for the **same** 5,370 polygons. `TOL = 0.012`
(~1.1 km) gives 330 k vertices / 1.3 MB.

Two filters make the national dataset usable on a tablet:

- `AREA_MIN = 0.002` deg² (~20 km²) drops single-pixel speckles — 115,279 rings become
  5,370 polygons while keeping ~97.5% of total zone area.
- `TOL = 0.012` deg Douglas-Peucker, applied per ring.

**3. Those two filters will punch white dots in your map, and you have to clean up
after them.** This is the bug that produced v1.0.1 — it was visible on a tablet before
anyone caught it in the geometry.

The source is a complete tessellation of CONUS, so a hole in one zone is only ever
correct if a *different* zone is drawn inside it. But each zone is fetched as its own
GeoJSON and filtered and simplified **independently**, which means the shared boundary
between zone A's hole and zone B's island is processed twice and the two copies drift
apart:

- `AREA_MIN` compares shoelace areas that differ slightly between the two copies, so
  one clears the threshold and the other does not;
- Douglas-Peucker sees the same boundary with *opposite winding and a different start
  vertex*, so it can collapse one copy and keep the other;
- when an outer ring collapses the whole shell is skipped, but holes are tested
  separately — so a hole can outlive the island meant to fill it.

Whatever survives alone renders as white. In v1.0.0 that was **406 of 2,410 holes
(16.8%), ~46,000 km²** of spurious white speckle.

The builder now runs in **two passes**: build all 19 zones, then index every surviving
outer ring and keep a hole only if a *majority* of sample points inside it are actually
covered by some other zone (`keep_hole()`). Scan-line midpoints are used rather than a
centroid, because these rings are concave enough that the centroid often falls outside
the ring. Holes bigger than `WATER_MIN = 0.05` deg² (~500 km²) are kept regardless —
at that size an unfilled hole is a real lake or a genuine no-data void, not an artifact.

v1.0.1 fills **306** such holes. Residual uncovered holes: **117 of 2,104 (5.6%)**, and
the large ones are deliberate. Re-check any rebuild with `diagnose_holes.py`.

⚠️ Rings are simplified **independently**, so two adjacent zones can disagree by up to
`TOL` along a shared edge. Invisible under a 40% fill at tablet zoom; visible if you
zoom to a seam. **Reference only — this is not a sub-kilometre product**, and the
underlying USDA map is a 1991–2020 climate normal, not a forecast. Do not make siting
decisions from a boundary pixel.

## Rendering notes

- `<tessellate>1</tessellate>` on every polygon so fills follow the ellipsoid.
- **No `<IconStyle>` in the zone styles, not even `scale 0`.** `LabelStyle scale 0`
  alone suppresses the centre labels. An `IconStyle` on a polygon style — even one
  scaled to zero — becomes a `SYMBOL(s:0)` on the polygon feature in ATAK's feature
  store, and the renderer then uses the default point icon as the polygon **fill
  texture**: every zone draws as white dots with black outlines, stretched and tiled
  across the fill. This is the bug that produced v1.0.2.
- No antimeridian handling needed — CONUS only; the verifier asserts every vertex sits
  inside −180…−60 / 20…55.
- Coordinates rounded to 4 dp (~11 m).

## Verification

`verify_hardiness_kmz.py` re-reads the built KMZ and checks it against the **live**
FeatureServer: no unclosed rings, no sub-4-point rings, no out-of-box vertices, and
no point falling in two zones at once. `diagnose_holes.py` is the companion check for
the white-dot failure mode above — it needs no network, reading only the built KMZ.

As published: **0 geometry defects, 14/14 city probes match** — Chicago 6b,
Park Ridge IL 6a, Minneapolis 5a, Denver 6a, Seattle 9a, Portland OR 9a, Bend OR 6b,
Phoenix 10a, Miami 11a, Houston 9b, Atlanta 8a, Boston 7a, Bismarck ND 4a,
Crescent City CA 9b.

## Loading onto a device

```sh
adb push usda-hardiness-zones-2023.kmz /sdcard/atak/overlays/
```

Then **Overlay Manager → Import / scan**, or restart ATAK — ATAK does not auto-import
a file dropped into `overlays/` while it is running.

🔴 This is a **vector** overlay. It belongs in `/sdcard/atak/overlays/`, not
`/sdcard/atak/grg/` — GRG expects georeferenced imagery and will not present a polygon
document usefully.

## ATAK data package

`usda-hardiness-zones-2023-datapackage.zip` is the same KMZ wrapped as a **Mission
Data Package**, for people who would rather not use `adb`. Import it the way you import
any data package — **Import Manager → Local SD**, or send it over TAK Server / Mission
Package transfer and accept the prompt. ATAK unpacks the KMZ into overlays itself; no
restart, no manual scan.

| | |
|---|---|
| Size | 1,315,737 B |
| sha256 | `bd09943f93ffe5eee06bdf12ec686fa882bd5b76fe77d9d09e1dc410ae904112` |
| Package UID | `a7f3c1d2-5e84-4b19-9c06-2f8d41b7e530` |
| Package name | `USDA Hardiness Zones 2023 v1.0.2` — `VERSION` in the builder, bump per release |
| Entries | `MANIFEST/manifest.xml` (890 B) + `usda-hardiness-zones-2023.kmz` (stored, not re-deflated) |
| `onReceiveDelete` | `false` — the overlay stays on the device after import |
| `contentType` | `KML` — **not** `KMZ`, see below |

The UID is **pinned in the builder**. Keep it stable across rebuilds so ATAK treats a
new build as an update to the same package rather than a second copy. The release
number is in the package *name* instead, which is what the Data Packages list shows, so
an operator can tell which build a device has.

The manifest's `contentType` parameter must be `KML`. ATAK only hands an extracted
entry to import resolvers whose declared content type string-equals that parameter,
and the resolver that handles `.kmz` files declares `KML` (its MIME type is the kmz
one). With `contentType="KMZ"` — what v1.0.1 shipped — ATAK extracts the file into
`tools/datapackage/files/<uid>/`, matches no resolver, and silently drops it: the
package shows up in Data Packages but nothing ever reaches `overlays/` or the map.

Build it with `python3 build_datapackage.py`. Entry timestamps are pinned, so like the
KMZ it is byte-reproducible — a rebuild lands on `bd09943f…` exactly.

---

Built by [Chicago Offline](https://chicagooffline.com).
