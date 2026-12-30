from pathlib import Path
import json
import io
import math
import numpy as np
from PIL import Image
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
IMAGE_DIR = DATA / "images"
META_DIR = DATA / "metadata"
MANIFEST = json.loads((META_DIR / "manifest.json").read_text(encoding="utf-8"))
LUTS = json.loads((META_DIR / "calibration_luts.json").read_text(encoding="utf-8"))
NAV = json.loads((META_DIR / "navigation.json").read_text(encoding="utf-8"))

# COMS-1 geostationary projection parameters. All distances are kilometres.
SUB_LON = float(NAV["projection"].split("(")[1].rstrip(")"))
A_EARTH = float(NAV["reference_ellipsoid"]["semi_major_axis_km"])
B_EARTH = float(NAV["reference_ellipsoid"]["semi_minor_axis_km"])
SAT_DISTANCE = float(NAV["satellite_distance_from_earth_center_km"])
E2 = 1.0 - (B_EARTH * B_EARTH) / (A_EARTH * A_EARTH)
WEB_R = 6378137.0
WEB_MAX_LAT = 85.0511287798066
MAP_CACHE = {}

app = FastAPI(
    title="COMS-1 Weather Analysis",
    version="0.6.0",
    description="Historical COMS-1 LRIT image analysis; not a live weather service.",
)
app.mount("/assets", StaticFiles(directory=ROOT / "frontend"), name="assets")
app.mount("/images", StaticFiles(directory=IMAGE_DIR), name="images")


def get_item(image_id: str):
    item = next((x for x in MANIFEST if x["id"] == image_id), None)
    if item is None:
        raise HTTPException(404, "Unknown image identifier")
    return item


def read_dn(item):
    """Read source pixels without silently converting or enhancing their values."""
    path = IMAGE_DIR / item["image"]
    if not path.is_file():
        raise HTTPException(404, f"Image file not found: {item['image']}")
    with Image.open(path) as im:
        if im.mode != "L":
            raise HTTPException(422, f"Expected 8-bit grayscale mode L; got {im.mode}: {path.name}")
        arr = np.asarray(im, dtype=np.uint8).copy()
    if arr.shape != (int(item["height"]), int(item["width"])):
        raise HTTPException(422, f"Image dimensions do not match manifest for {path.name}")
    return arr


def calibrated(item):
    dn = read_dn(item)
    lut = np.asarray(LUTS[item["channel"]]["values"], dtype=np.float32)
    if lut.size != 256:
        raise HTTPException(422, f"Expected a 256-entry LUT for channel {item['channel']}")
    valid = (dn >= 1) & (dn <= 237) & np.isfinite(lut[dn]) & (lut[dn] > 0)
    temp = np.full(dn.shape, np.nan, dtype=np.float32)
    temp[valid] = lut[dn[valid]]
    return dn, temp, valid


def colorize_temperature(temp, valid):
    out = np.zeros((*temp.shape, 3), dtype=np.uint8)
    vals = temp[valid]
    if vals.size:
        t = np.clip((vals - 180.0) / 140.0, 0.0, 1.0)
        stops = np.array([[42, 35, 112], [35, 105, 190], [65, 180, 190],
                          [220, 220, 105], [235, 125, 55]], dtype=np.float32)
        pos = t * (len(stops) - 1)
        ix = np.minimum(pos.astype(np.int32), len(stops) - 2)
        frac = (pos - ix)[:, None]
        rgb = stops[ix] * (1.0 - frac) + stops[ix + 1] * frac
        out[valid] = np.clip(rgb, 0, 255).astype(np.uint8)
    out[~valid] = [24, 29, 39]
    return Image.fromarray(out, "RGB")


def _scan_angles_deg(x, y):
    """Convert zero-based PNG pixel coordinates to GEOS scan angles in degrees."""
    column = np.asarray(x, dtype=np.float64) + 1.0
    line = np.asarray(y, dtype=np.float64) + 1.0
    scan_x = (column - float(NAV["coff"])) * 65536.0 / float(NAV["cfac"])
    scan_y = (line - float(NAV["loff"])) * 65536.0 / float(NAV["lfac"])
    return scan_x, scan_y


def _geodetic_to_ecef(lat_deg, lon_deg):
    """Geodetic latitude/longitude to ellipsoidal ECEF, satellite-centred frame."""
    lat = np.deg2rad(np.asarray(lat_deg, dtype=np.float64))
    lon = np.deg2rad(np.asarray(lon_deg, dtype=np.float64) - SUB_LON)
    sin_lat = np.sin(lat)
    n = A_EARTH / np.sqrt(1.0 - E2 * sin_lat * sin_lat)
    x = n * np.cos(lat) * np.cos(lon)
    y = n * np.cos(lat) * np.sin(lon)
    z = n * (1.0 - E2) * sin_lat
    return x, y, z


def _ecef_to_geodetic_latitude(x, y, z):
    """Convert ECEF to geodetic latitude using a convergent iterative solution."""
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1.0 - E2))
    for _ in range(8):
        sin_lat = np.sin(lat)
        n = A_EARTH / np.sqrt(1.0 - E2 * sin_lat * sin_lat)
        h = p / np.maximum(np.cos(lat), 1e-15) - n
        lat_next = np.arctan2(z, p * (1.0 - E2 * n / (n + h)))
        if np.all(np.abs(lat_next - lat) < 1e-13):
            lat = lat_next
            break
        lat = lat_next
    return lat


def pixel_to_latlon(x: float, y: float):
    """Intersect a COMS-1 GEOS scan ray with the metadata reference ellipsoid.

    Uses one ellipsoid/satellite geometry for both forward and inverse transforms.
    Scan convention follows the supplied CGMS/LRIT navigation metadata.
    """
    sx_deg, sy_deg = _scan_angles_deg(float(x), float(y))
    sx, sy = math.radians(float(sx_deg)), math.radians(float(sy_deg))
    # Satellite-frame ray direction, parameterised from the satellite towards Earth.
    # In GEOS sweep-y, positive scan-y points north; LFAC < 0 maps north to smaller rows.
    dx = -math.cos(sx) * math.cos(sy)
    dy = math.sin(sx) * math.cos(sy)
    # LRIT LFAC is negative: positive GEOS scan-y is north, and
    # increasing image line number moves south.
    dz = math.sin(sy)
    inv_a2 = 1.0 / (A_EARTH * A_EARTH)
    inv_b2 = 1.0 / (B_EARTH * B_EARTH)
    qa = (dx * dx + dy * dy) * inv_a2 + dz * dz * inv_b2
    qb = 2.0 * SAT_DISTANCE * dx * inv_a2
    qc = SAT_DISTANCE * SAT_DISTANCE * inv_a2 - 1.0
    disc = qb * qb - 4.0 * qa * qc
    if disc < 0.0:
        return None
    t = (-qb - math.sqrt(max(0.0, disc))) / (2.0 * qa)
    if t <= 0.0:
        return None
    ex = SAT_DISTANCE + t * dx
    ey = t * dy
    ez = t * dz
    lat = float(np.rad2deg(_ecef_to_geodetic_latitude(ex, ey, ez)))
    lon = SUB_LON + math.degrees(math.atan2(ey, ex))
    lon = (lon + 180.0) % 360.0 - 180.0
    return {"latitude": lat, "longitude": lon}


def _geodetic_to_scan(lat_deg, lon_unwrapped_deg):
    """Forward ellipsoidal GEOS projection; returns scan angles in degrees."""
    x, y, z = _geodetic_to_ecef(lat_deg, lon_unwrapped_deg)
    rx = SAT_DISTANCE - x
    ry = -y
    rz = -z
    rng = np.sqrt(rx * rx + ry * ry + rz * rz)
    # Sweep=y: x scan is atan2(-ry, rx), y scan is asin(-z/range).
    scan_x = np.arctan2(-ry, rx)
    # Positive scan-y points north in the GEOS sweep-y convention.
    scan_y = np.arcsin(np.clip(-rz / rng, -1.0, 1.0))
    # A surface point is visible only when the satellite lies above its tangent plane.
    nx, ny, nz = x / (A_EARTH * A_EARTH), y / (A_EARTH * A_EARTH), z / (B_EARTH * B_EARTH)
    visible = ((SAT_DISTANCE - x) * nx + (-y) * ny + (-z) * nz) > 0.0
    return np.rad2deg(scan_x), np.rad2deg(scan_y), visible


def _source_pixel_from_latlon(lat_deg, lon_unwrapped_deg):
    scan_x, scan_y, visible = _geodetic_to_scan(lat_deg, lon_unwrapped_deg)
    col = scan_x * float(NAV["cfac"]) / 65536.0 + float(NAV["coff"]) - 1.0
    row = scan_y * float(NAV["lfac"]) / 65536.0 + float(NAV["loff"]) - 1.0
    return col, row, visible


@app.get("/")
def home():
    return FileResponse(ROOT / "frontend" / "index.html")

@app.get("/api/observations")
def observations():
    epochs = sorted({x["timestamp_utc"] for x in MANIFEST})
    return {"mission":"COMS-1 (Chollian-1)", "product":"LRIT reconstructed image replay",
            "observations_utc":epochs, "images":MANIFEST,
            "channels":list(LUTS.keys()), "status":"historical"}


@app.get("/api/navigation/{image_id}")
def navigation_summary(image_id: str):
    item = get_item(image_id)
    center = pixel_to_latlon(NAV["coff"] - 1, NAV["loff"] - 1)
    corners = {
        "top_left": pixel_to_latlon(0, 0),
        "top_right": pixel_to_latlon(item["width"] - 1, 0),
        "bottom_left": pixel_to_latlon(0, item["height"] - 1),
        "bottom_right": pixel_to_latlon(item["width"] - 1, item["height"] - 1),
    }
    return {
        "image_id": image_id,
        "projection": NAV["projection"],
        "satellite_longitude_deg": SUB_LON,
        "navigation_parameters": {k: NAV[k] for k in ("cfac", "lfac", "coff", "loff")},
        "pixel_coordinate_convention": "zero-based composite PNG x/y",
        "center_reference_pixel": {"x": NAV["coff"] - 1, "y": NAV["loff"] - 1, **center},
        "corner_coordinates": corners,
        "note": "A null corner means that pixel lies beyond the visible Earth disk. Coordinates use the geostationary ellipsoid intersection model; atmospheric parallax and terrain elevation are not corrected."
    }

@app.get("/api/coordinate/{image_id}")
def pixel_coordinate(image_id: str, x: float, y: float):
    item = get_item(image_id)
    if x < 0 or y < 0 or x >= item["width"] or y >= item["height"]:
        raise HTTPException(400, "Pixel coordinates are outside this image")
    result = pixel_to_latlon(x, y)
    if result is None:
        return {"visible": False, "x": x, "y": y,
                "message": "This pixel is outside the visible Earth disk."}
    return {"visible": True, "x": x, "y": y, **result,
            "projection": NAV["projection"],
            "note": "Geostationary surface-intersection coordinate; not corrected for cloud-top parallax."}



def map_overlay(item, product="dn", max_width=1100):
    """Warp a GEOS image to a regular Web-Mercator grid with limb masking.

    Longitude is kept continuous around the satellite longitude while building
    the raster extent. The returned Leaflet bounds may therefore extend beyond
    +180 degrees; Leaflet's world wrapping displays the same continuous footprint.
    """
    if product not in ("dn", "bt", "enhanced"):
        raise HTTPException(400, "product must be 'dn', 'enhanced' or 'bt'")
    cache_key = (item["id"], product, int(max_width))
    if cache_key in MAP_CACHE:
        return MAP_CACHE[cache_key]

    src = read_dn(item)
    height, width = src.shape

    # Sample the complete source-image perimeter densely. This captures the
    # geographic extent of the actual rectangular image, not the whole Earth disk.
    n_edge = max(800, int(max(width, height) * 1.5))
    xs = np.linspace(0, width - 1, n_edge, dtype=np.float64)
    ys = np.linspace(0, height - 1, n_edge, dtype=np.float64)
    bx = np.concatenate((xs, xs, np.zeros_like(ys), np.full_like(ys, width - 1)))
    by = np.concatenate((np.zeros_like(xs), np.full_like(xs, height - 1), ys, ys))

    # Use the exact ellipsoid ray intersection for every boundary point.
    sx_deg, sy_deg = _scan_angles_deg(bx, by)
    sx = np.deg2rad(sx_deg)
    sy = np.deg2rad(sy_deg)
    dx = -np.cos(sx) * np.cos(sy)
    dy = np.sin(sx) * np.cos(sy)
    dz = np.sin(sy)
    inv_a2 = 1.0 / (A_EARTH * A_EARTH)
    inv_b2 = 1.0 / (B_EARTH * B_EARTH)
    qa = (dx * dx + dy * dy) * inv_a2 + dz * dz * inv_b2
    qb = 2.0 * SAT_DISTANCE * dx * inv_a2
    qc = SAT_DISTANCE * SAT_DISTANCE * inv_a2 - 1.0
    disc = qb * qb - 4.0 * qa * qc
    visible_edge = disc >= 0.0
    if not np.any(visible_edge):
        raise HTTPException(422, "No visible Earth pixels found in this image")
    t = (-qb[visible_edge] - np.sqrt(np.maximum(0.0, disc[visible_edge]))) / (2.0 * qa[visible_edge])
    ex = SAT_DISTANCE + t * dx[visible_edge]
    ey = t * dy[visible_edge]
    ez = t * dz[visible_edge]
    lat_edge = np.rad2deg(_ecef_to_geodetic_latitude(ex, ey, ez))
    lon_edge = SUB_LON + np.rad2deg(np.arctan2(ey, ex))
    # Unwrap around sub-satellite longitude to avoid a discontinuity at ±180°.
    lon_edge = SUB_LON + ((lon_edge - SUB_LON + 180.0) % 360.0 - 180.0)
    lat_edge = np.clip(lat_edge, -WEB_MAX_LAT, WEB_MAX_LAT)

    # A rectangular image can contain interior extrema; include centre cross samples.
    cx = np.linspace(0, width - 1, max(500, n_edge // 2), dtype=np.float64)
    cy = np.linspace(0, height - 1, max(500, n_edge // 2), dtype=np.float64)
    qx = np.concatenate((cx, np.full_like(cy, (width - 1) / 2.0)))
    qy = np.concatenate((np.full_like(cx, (height - 1) / 2.0), cy))
    qsx, qsy = _scan_angles_deg(qx, qy)
    qsx, qsy = np.deg2rad(qsx), np.deg2rad(qsy)
    qdx, qdy, qdz = -np.cos(qsx) * np.cos(qsy), np.sin(qsx) * np.cos(qsy), np.sin(qsy)
    qA = (qdx*qdx + qdy*qdy)*inv_a2 + qdz*qdz*inv_b2
    qB = 2.0*SAT_DISTANCE*qdx*inv_a2
    qC = SAT_DISTANCE*SAT_DISTANCE*inv_a2 - 1.0
    qdisc = qB*qB - 4.0*qA*qC
    qvis = qdisc >= 0.0
    if np.any(qvis):
        qt = (-qB[qvis] - np.sqrt(np.maximum(0.0, qdisc[qvis]))) / (2.0*qA[qvis])
        qex = SAT_DISTANCE + qt*qdx[qvis]
        qey = qt*qdy[qvis]
        qez = qt*qdz[qvis]
        qlat = np.rad2deg(_ecef_to_geodetic_latitude(qex, qey, qez))
        qlon = SUB_LON + np.rad2deg(np.arctan2(qey, qex))
        qlon = SUB_LON + ((qlon - SUB_LON + 180.0) % 360.0 - 180.0)
        lat_edge = np.concatenate((lat_edge, np.clip(qlat, -WEB_MAX_LAT, WEB_MAX_LAT)))
        lon_edge = np.concatenate((lon_edge, qlon))

    rad_lon = np.deg2rad(lon_edge)
    rad_lat = np.deg2rad(lat_edge)
    mx = WEB_R * rad_lon
    my = WEB_R * np.log(np.tan(math.pi / 4.0 + rad_lat / 2.0))
    xmin, xmax = float(np.min(mx)), float(np.max(mx))
    ymin, ymax = float(np.min(my)), float(np.max(my))
    if not all(math.isfinite(v) for v in (xmin, xmax, ymin, ymax)) or xmax <= xmin or ymax <= ymin:
        raise HTTPException(422, "Could not determine a valid geographic image extent")

    out_w = int(max_width)
    out_h = max(1, int(round(out_w * (ymax - ymin) / (xmax - xmin))))
    if out_h > 1600:
        out_h = 1600
        out_w = max(1, int(round(out_h * (xmax - xmin) / (ymax - ymin))))
    gx = np.linspace(xmin, xmax, out_w, dtype=np.float64)
    gy = np.linspace(ymax, ymin, out_h, dtype=np.float64)
    grid_x, grid_y = np.meshgrid(gx, gy)
    lon_grid = np.rad2deg(grid_x / WEB_R)  # intentionally unwrapped
    lat_grid = np.rad2deg(2.0 * np.arctan(np.exp(grid_y / WEB_R)) - math.pi / 2.0)

    src_col, src_row, earth_visible = _source_pixel_from_latlon(lat_grid, lon_grid)
    finite = np.isfinite(src_col) & np.isfinite(src_row)
    # Round only after clipping finite values to avoid integer overflow warnings.
    safe_col = np.where(finite, src_col, -1.0)
    safe_row = np.where(finite, src_row, -1.0)
    ix = np.rint(safe_col).astype(np.int32)
    iy = np.rint(safe_row).astype(np.int32)
    inside = finite & earth_visible & (ix >= 0) & (ix < width) & (iy >= 0) & (iy < height)

    sampled = np.zeros((out_h, out_w), dtype=np.uint8)
    sampled[inside] = src[iy[inside], ix[inside]]
    if product == "bt":
        lut = np.asarray(LUTS[item["channel"]]["values"], dtype=np.float32)
        if lut.size != 256:
            raise HTTPException(422, f"Expected a 256-entry LUT for channel {item['channel']}")
        valid = inside & (sampled >= 1) & (sampled <= 237) & np.isfinite(lut[sampled]) & (lut[sampled] > 0)
        temp = np.full(sampled.shape, np.nan, dtype=np.float32)
        temp[valid] = lut[sampled[valid]]
        rgb = np.asarray(colorize_temperature(temp, valid), dtype=np.uint8)
    else:
        # Preserve every nonzero reconstructed DN in image-display products.
        # The 1–237 range is used only to calculate a conservative display stretch.
        valid = inside & (sampled > 0)
        if product == "enhanced":
            # Per-image 2nd–98th percentile display stretch. This changes display
            # contrast only; source DN values and scientific metrics remain untouched.
            source_valid = src[(src >= 1) & (src <= 237)]
            if source_valid.size:
                lo, hi = np.percentile(source_valid, [2, 98]).astype(float)
                if hi <= lo:
                    hi = lo + 1.0
            else:
                lo, hi = 0.0, 255.0
            stretched = np.clip((sampled.astype(np.float32) - lo) * (255.0 / (hi - lo)), 0, 255).astype(np.uint8)
            rgb = np.repeat(stretched[:, :, None], 3, axis=2)
        else:
            lo, hi = None, None
            rgb = np.repeat(sampled[:, :, None], 3, axis=2)

    rgba = np.zeros((out_h, out_w, 4), dtype=np.uint8)
    rgba[:, :, :3] = rgb
    rgba[:, :, 3] = np.where(valid, 230, 0).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG", optimize=True)

    west = math.degrees(xmin / WEB_R)
    east = math.degrees(xmax / WEB_R)
    south = math.degrees(2.0 * math.atan(math.exp(ymin / WEB_R)) - math.pi / 2.0)
    north = math.degrees(2.0 * math.atan(math.exp(ymax / WEB_R)) - math.pi / 2.0)
    result = {
        "png": buf.getvalue(),
        "bounds": [[float(south), float(west)], [float(north), float(east)]],
        "width": out_w,
        "height": out_h,
        "crs": "EPSG:3857",
        "navigation_status": "PROJ_CROSSCHECKED_CONTROL_POINTS_PENDING",
        "note": "Ellipsoidal GEOS sweep-y geometry uses positive scan-y northward and the navigation.json reference ellipsoid/satellite distance. Forward and inverse transforms were numerically cross-checked against PROJ. Independent coastline/control-point validation, original DN preservation, cloud parallax, and terrain correction remain outstanding.",
        "valid_pixel_count": int(np.count_nonzero(valid)),
        "transparent_pixel_count": int(valid.size - np.count_nonzero(valid)),
        "display_stretch": ({"method": "per-image 2nd–98th percentile", "minimum_dn": float(lo), "maximum_dn": float(hi), "scientific_values_modified": False} if product == "enhanced" else None),
    }
    MAP_CACHE[cache_key] = result | {"png": buf.getvalue()}
    return MAP_CACHE[cache_key]

@app.get("/api/map/{image_id}")
def map_metadata(image_id: str, product: str="dn"):
    item=get_item(image_id)
    if product not in ("dn","enhanced","bt"):
        raise HTTPException(400,"product must be 'dn', 'enhanced' or 'bt'")
    result=map_overlay(item,product)
    return {k:v for k,v in result.items() if k!="png"} | {
        "image_url":f"/api/map-image/{image_id}.png?product={product}"
    }

@app.get("/api/map-image/{image_id}.png")
def map_png(image_id: str, product: str="dn"):
    item=get_item(image_id)
    if product not in ("dn","enhanced","bt"):
        raise HTTPException(400,"product must be 'dn', 'enhanced' or 'bt'")
    result=map_overlay(item,product)
    return Response(result["png"],media_type="image/png",
                    headers={"Cache-Control":"public, max-age=3600"})


def _sample_on_common_geographic_grid(item, lat_grid, lon_grid):
    """Nearest-neighbour sample an image on a shared EPSG:4326 grid.

    The same navigation model is used for every COMS-1 composite. DN values are
    not interpolated: nearest-neighbour sampling preserves reconstructed integer
    counts. Invalid DN values and out-of-image/space pixels are masked.
    """
    src = read_dn(item)
    src_col, src_row, earth_visible = _source_pixel_from_latlon(lat_grid, lon_grid)
    finite = np.isfinite(src_col) & np.isfinite(src_row)
    ix = np.rint(np.where(finite, src_col, -1.0)).astype(np.int32)
    iy = np.rint(np.where(finite, src_row, -1.0)).astype(np.int32)
    inside = finite & earth_visible & (ix >= 0) & (ix < src.shape[1]) & (iy >= 0) & (iy < src.shape[0])
    sampled = np.zeros(lat_grid.shape, dtype=np.uint8)
    sampled[inside] = src[iy[inside], ix[inside]]
    valid = inside & (sampled >= 1) & (sampled <= 237)
    return sampled, valid, inside


def temporal_difference(from_item, to_item, grid_width=1500):
    """Compare two observations after resampling to a common geographic grid.

    All observations use the same COMS-1 GEOS navigation parameters. The
    geographic grid is bounded by the smaller source footprint; each image is
    independently inverse-mapped onto that grid. This is navigation-based
    co-registration, not feature-based image alignment and not cloud-parallax
    correction. Nearest-neighbour sampling preserves the discrete DN values.
    """
    if from_item["channel"] != to_item["channel"]:
        raise HTTPException(400, "Temporal differences require matching spectral channels")

    # Identical navigation metadata means the smaller source rectangle defines
    # the common scan-domain footprint for this pair (including partial final
    # observations). Use its actual geospatial footprint as the geographic grid.
    common_item = from_item if (from_item["height"] <= to_item["height"]) else to_item
    footprint = map_overlay(common_item, "dn", max_width=1100)
    (south, west), (north, east) = footprint["bounds"]
    if not all(math.isfinite(v) for v in (south, west, north, east)) or north <= south or east <= west:
        raise HTTPException(422, "Could not determine common geographic footprint")

    # A regular geographic grid makes corresponding samples share latitude and
    # longitude, unlike the previous top-left source-array crop. Grid width is
    # fixed; height follows the geographic extent aspect ratio, capped for memory.
    grid_width = int(grid_width)
    if grid_width < 300 or grid_width > 2400:
        raise HTTPException(400, "grid_width must be between 300 and 2400")
    grid_height = max(1, int(round(grid_width * (north - south) / (east - west))))
    if grid_height > 1400:
        grid_height = 1400
        grid_width = max(1, int(round(grid_height * (east - west) / (north - south))))

    lon_axis = np.linspace(west, east, grid_width, dtype=np.float64)
    lat_axis = np.linspace(north, south, grid_height, dtype=np.float64)
    lon_grid, lat_grid = np.meshgrid(lon_axis, lat_axis)

    a, valid_a, coverage_a = _sample_on_common_geographic_grid(from_item, lat_grid, lon_grid)
    b, valid_b, coverage_b = _sample_on_common_geographic_grid(to_item, lat_grid, lon_grid)
    valid = valid_a & valid_b
    delta = b.astype(np.int16) - a.astype(np.int16)
    vals = delta[valid]
    if vals.size == 0:
        raise HTTPException(422, "No valid common geographic pixels are available for this comparison")

    # Symmetric diverging visualization. Percentile limit affects display only.
    lim = max(1.0, float(np.percentile(np.abs(vals), 98)))
    norm = np.clip(delta.astype(np.float32) / lim, -1.0, 1.0)
    rgb = np.zeros((*delta.shape, 3), dtype=np.uint8)
    neg = valid & (norm < 0)
    pos = valid & (norm > 0)
    zero = valid & (norm == 0)
    rgb[zero] = [132, 132, 132]
    mag = np.abs(norm)
    # Negative DN changes use a neutral graphite-to-silver ramp. The previous
    # blue ramp was visually noisy against the orange positive-change pixels.
    # Keeping the negative channel achromatic removes blue without hiding sign.
    negative_gray = (82 + 112 * (1-mag[neg])).astype(np.uint8)
    rgb[neg, 0] = negative_gray
    rgb[neg, 1] = negative_gray
    rgb[neg, 2] = negative_gray
    rgb[pos, 0] = (175 + 80 * mag[pos]).astype(np.uint8)
    rgb[pos, 1] = (115 + 35 * (1-mag[pos])).astype(np.uint8)
    rgb[pos, 2] = (55 + 30 * (1-mag[pos])).astype(np.uint8)
    rgba = np.zeros((*delta.shape, 4), dtype=np.uint8)
    rgba[:, :, :3] = rgb
    rgba[:, :, 3] = np.where(valid, 245, 0).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG", optimize=True)

    total = int(valid.size)
    valid_count = int(vals.size)
    geom_overlap = coverage_a & coverage_b
    abs_vals = np.abs(vals)
    median_abs = float(np.median(abs_vals))
    robust_sigma = float(1.4826 * np.median(np.abs(abs_vals - median_abs)))
    anomaly_threshold = median_abs + 3.0 * robust_sigma
    anomaly_count = int(np.count_nonzero(abs_vals > anomaly_threshold))
    stats = {
        "from_timestamp_utc": from_item["timestamp_utc"],
        "to_timestamp_utc": to_item["timestamp_utc"],
        "channel": from_item["channel"],
        "common_grid_width": int(grid_width),
        "common_grid_height": int(grid_height),
        "common_grid_crs": "EPSG:4326",
        "common_grid_bounds": {"west_unwrapped_deg": round(float(west), 6), "east_unwrapped_deg": round(float(east), 6),
                                "south_deg": round(float(south), 6), "north_deg": round(float(north), 6)},
        "valid_overlap_pixel_count": valid_count,
        "valid_overlap_percent_of_grid": round(valid_count / total * 100.0, 3),
        "geometric_overlap_pixel_count": int(np.count_nonzero(geom_overlap)),
        "source_a_valid_pixel_count_on_grid": int(np.count_nonzero(valid_a)),
        "source_b_valid_pixel_count_on_grid": int(np.count_nonzero(valid_b)),
        "mean_absolute_dn_change": round(float(np.mean(np.abs(vals))), 3),
        "median_absolute_dn_change": round(median_abs, 3),
        "robust_change_sigma_dn": round(robust_sigma, 3),
        "anomaly_threshold_dn": round(anomaly_threshold, 3),
        "anomaly_pixel_count": anomaly_count,
        "anomaly_pixel_percent": round(anomaly_count / vals.size * 100.0, 3),
        "median_signed_dn_change": round(float(np.median(vals)), 3),
        "p95_absolute_dn_change": round(float(np.percentile(np.abs(vals), 95)), 3),
        "mean_signed_dn_change": round(float(np.mean(vals)), 3),
        "display_symmetric_limit_dn": round(lim, 3),
        "units": "reconstructed grayscale DN (not calibrated radiance or temperature)",
        "mask_policy": "Each image is sampled independently on the same geographic grid using nearest-neighbour DN sampling. DN 0 and DN 238–255, space, and out-of-image pixels are excluded.",
        "alignment": "Navigation-based geographic co-registration on a common EPSG:4326 grid. The observations share one navigation parameter set; no feature-based shift estimation, cloud-top parallax correction, or independent coastline validation is applied.",
        "registration_status": "COMMON_GEOGRAPHIC_GRID_NAVIGATION_BASED",
        "registration_error_pixels": None,
        "registration_error_note": "No independent ground-control points or feature-based residual estimate are available; numerical reprojection consistency is not an independent geolocation accuracy measurement.",
        "sampling": "Nearest neighbour; integer reconstructed DN values are preserved.",
        "grid_resolution_degrees": {"longitude": round(float((east-west) / max(1, grid_width-1)), 6),
                                     "latitude": round(float((north-south) / max(1, grid_height-1)), 6)},
        "caveat": "Geographic registration removes source-array crop mismatch but does not correct cloud parallax, atmospheric feature height, temporal scene evolution, or uncertain original DN preservation. Interpret as registered reconstructed-DN differences only."
    }
    return stats, buf.getvalue()

FALSE_COLOR_CACHE = {}


def false_color_product(reference_id: str, red_channel="IR1", green_channel="WV", blue_channel="SWIR", grid_width=1000):
    """Create an RGB channel composite on a shared navigation-derived geographic grid.

    RGB values are display-stretched reconstructed grayscale DN, not calibrated
    radiance/reflectance. Each channel is sampled independently with nearest neighbour.
    """
    reference = get_item(reference_id)
    timestamp = reference["timestamp_utc"]
    assignment = {"R": red_channel, "G": green_channel, "B": blue_channel}
    if set(assignment.values()) != {"IR1", "WV", "SWIR"}:
        raise HTTPException(400, "Assign IR1, WV and SWIR exactly once across RGB channels")
    by_channel = {x["channel"]: x for x in MANIFEST if x["timestamp_utc"] == timestamp}
    if set(by_channel) != {"IR1", "WV", "SWIR"}:
        raise HTTPException(404, "A complete three-channel observation is not available for this timestamp")

    # The smallest channel footprint bounds the common geographic grid, avoiding
    # invented values where one of the channel composites has incomplete coverage.
    common_item = min(by_channel.values(), key=lambda x: x["height"])
    footprint = map_overlay(common_item, "dn", max_width=1000)
    (south, west), (north, east) = footprint["bounds"]
    grid_width = int(grid_width)
    if grid_width < 300 or grid_width > 1400:
        raise HTTPException(400, "grid_width must be between 300 and 1400")
    grid_height = max(1, int(round(grid_width * (north - south) / (east - west))))
    grid_height = min(grid_height, 1000)
    lon_axis = np.linspace(west, east, grid_width, dtype=np.float64)
    lat_axis = np.linspace(north, south, grid_height, dtype=np.float64)
    lon_grid, lat_grid = np.meshgrid(lon_axis, lat_axis)

    sampled = {}
    masks = {}
    stretches = {}
    for rgb_key, channel in assignment.items():
        arr, valid, _ = _sample_on_common_geographic_grid(by_channel[channel], lat_grid, lon_grid)
        sampled[rgb_key] = arr
        masks[rgb_key] = valid
        vals = arr[valid]
        if vals.size == 0:
            raise HTTPException(422, f"No valid pixels available for {channel}")
        lo, hi = np.percentile(vals.astype(np.float32), [2, 98]).astype(float)
        if hi <= lo:
            hi = lo + 1.0
        stretches[rgb_key] = {"channel": channel, "minimum_dn_p2": round(float(lo), 3), "maximum_dn_p98": round(float(hi), 3)}

    valid_all = masks["R"] & masks["G"] & masks["B"]
    rgb = np.zeros((grid_height, grid_width, 3), dtype=np.uint8)
    for i, key in enumerate(("R", "G", "B")):
        lo = stretches[key]["minimum_dn_p2"]
        hi = stretches[key]["maximum_dn_p98"]
        rgb[:, :, i] = np.clip((sampled[key].astype(np.float32) - lo) * (255.0 / (hi - lo)), 0, 255).astype(np.uint8)
    rgba = np.zeros((grid_height, grid_width, 4), dtype=np.uint8)
    rgba[:, :, :3] = rgb
    rgba[:, :, 3] = np.where(valid_all, 245, 0).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG", optimize=True)
    return {
        "png": buf.getvalue(),
        "timestamp_utc": timestamp,
        "width": grid_width,
        "height": grid_height,
        "crs": "EPSG:4326",
        "bounds": [[float(south), float(west)], [float(north), float(east)]],
        "rgb_assignment": assignment,
        "channel_stretches": stretches,
        "valid_common_pixels": int(np.count_nonzero(valid_all)),
        "valid_common_percent": round(float(np.count_nonzero(valid_all) / valid_all.size * 100.0), 3),
        "stretch_method": "Independent per-channel 2nd–98th percentile display stretch",
        "sampling": "Nearest-neighbour navigation-based resampling to a common EPSG:4326 grid",
        "interpretation": "Exploratory false-colour composite of reconstructed grayscale DN. RGB intensities are display-scaled and are not calibrated radiance, reflectance, or physical colour.",
        "limitations": ["Original DN preservation through compressed-image decoding is unverified", "Channel-specific spectral calibration is not applied", "Cloud-top parallax and independent coastline/control-point validation are not applied", "The common footprint is limited by the smallest channel image"],
    }


@app.get("/api/false-colour/{reference_id}")
def false_colour_metadata(reference_id: str, red: str="IR1", green: str="WV", blue: str="SWIR"):
    key = (reference_id, red, green, blue)
    if key not in FALSE_COLOR_CACHE:
        result = false_color_product(reference_id, red, green, blue)
        FALSE_COLOR_CACHE[key] = result
    result = FALSE_COLOR_CACHE[key]
    return {k: v for k, v in result.items() if k != "png"} | {
        "image_url": f"/api/false-colour-image/{reference_id}.png?red={red}&green={green}&blue={blue}"
    }


@app.get("/api/false-colour-image/{reference_id}.png")
def false_colour_png(reference_id: str, red: str="IR1", green: str="WV", blue: str="SWIR"):
    key = (reference_id, red, green, blue)
    if key not in FALSE_COLOR_CACHE:
        FALSE_COLOR_CACHE[key] = false_color_product(reference_id, red, green, blue)
    return Response(FALSE_COLOR_CACHE[key]["png"], media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})



SEGMENT_CACHE = {}

def segment_cloud_regions(image_id: str, percentile: float = 65.0, polarity: str = "bright", min_area: int = 80):
    """Exploratory threshold segmentation of reconstructed grayscale DN."""
    from scipy import ndimage
    item = get_item(image_id)
    if not 5 <= percentile <= 95: raise HTTPException(400, "percentile must be between 5 and 95")
    if polarity not in ("bright", "dark"): raise HTTPException(400, "polarity must be bright or dark")
    if not 10 <= min_area <= 10000: raise HTTPException(400, "min_area must be between 10 and 10000")
    dn = read_dn(item)
    valid = (dn >= 1) & (dn <= 237)
    values = dn[valid]
    if values.size == 0: raise HTTPException(422, "No valid reconstructed DN pixels")
    threshold = float(np.percentile(values, percentile if polarity == "bright" else 100-percentile))
    candidate = valid & ((dn >= threshold) if polarity == "bright" else (dn <= threshold))
    # 8-connected components; small isolated detections are excluded from inventory.
    labels, count = ndimage.label(candidate, structure=np.ones((3,3), dtype=np.uint8))
    sizes = np.bincount(labels.ravel(), minlength=count+1)
    keep = np.flatnonzero(sizes >= int(min_area)); keep = keep[keep != 0]
    records=[]
    palette=np.array([[42,214,201],[255,178,54],[120,155,255],[231,110,190],[170,220,110],[255,112,82]],dtype=np.uint8)
    rgb=np.zeros((*dn.shape,3),dtype=np.uint8)
    for idx,label_id in enumerate(sorted(keep, key=lambda z: sizes[z], reverse=True)):
        yy,xx=np.where(labels==label_id)
        if not len(xx): continue
        cx=float(xx.mean()); cy=float(yy.mean())
        geo=pixel_to_latlon(cx,cy)
        rgb[labels==label_id]=palette[idx % len(palette)]
        records.append({"id":len(records)+1,"pixel_area":int(len(xx)),"centroid_x":round(cx,2),"centroid_y":round(cy,2),"bbox":{"x_min":int(xx.min()),"y_min":int(yy.min()),"x_max":int(xx.max()),"y_max":int(yy.max())},"mean_dn":round(float(dn[labels==label_id].mean()),2),"latitude":round(float(geo["latitude"]),5) if geo else None,"longitude":round(float(geo["longitude"]),5) if geo else None})
    # Transparent background makes the segmentation overlay usable over source imagery.
    rgba=np.zeros((*dn.shape,4),dtype=np.uint8); rgba[:,:,:3]=rgb; rgba[:,:,3]=(labels>0).astype(np.uint8)*190
    # Keep only components that passed minimum-area filtering.
    keep_mask=np.isin(labels,keep); rgba[:,:,3]=keep_mask.astype(np.uint8)*190
    out=io.BytesIO(); Image.fromarray(rgba,"RGBA").save(out,format="PNG")
    return {"image_id":image_id,"timestamp_utc":item["timestamp_utc"],"channel":item["channel"],"threshold_dn":round(threshold,2),"polarity":polarity,"percentile":percentile,"minimum_component_area_pixels":int(min_area),"valid_source_pixels":int(valid.sum()),"candidate_pixels":int(candidate.sum()),"component_count":len(records),"components":records,"mask_png":out.getvalue(),"method":"Percentile threshold on reconstructed 8-bit grayscale DN followed by 8-connected component labelling. Components are image regions, not validated meteorological cloud objects.","limitations":["DN values are reconstructed and not verified original counts","Thresholding can include non-cloud texture and exclude clouds with similar DN to background","Pixel area is not corrected for geographic pixel-area variation","Segmentation is exploratory, not a validated cloud classifier"]}

@app.get("/api/segmentation/{image_id}")
def segmentation_metadata(image_id: str, percentile: float=65.0, polarity: str="bright", min_area: int=80):
    key=(image_id,float(percentile),polarity,int(min_area))
    if key not in SEGMENT_CACHE: SEGMENT_CACHE[key]=segment_cloud_regions(image_id,percentile,polarity,min_area)
    result=SEGMENT_CACHE[key]
    return {k:v for k,v in result.items() if k!="mask_png"} | {"mask_url":f"/api/segmentation-mask/{image_id}.png?percentile={percentile}&polarity={polarity}&min_area={min_area}"}

@app.get("/api/segmentation-mask/{image_id}.png")
def segmentation_mask(image_id: str, percentile: float=65.0, polarity: str="bright", min_area: int=80):
    key=(image_id,float(percentile),polarity,int(min_area))
    if key not in SEGMENT_CACHE: SEGMENT_CACHE[key]=segment_cloud_regions(image_id,percentile,polarity,min_area)
    return Response(SEGMENT_CACHE[key]["mask_png"],media_type="image/png",headers={"Cache-Control":"no-store"})


TRACK_CACHE = {}

def _haversine_km(lat1, lon1, lat2, lon2):
    r=6371.0088
    p1,p2=np.radians(lat1),np.radians(lat2)
    dp=np.radians(lat2-lat1)
    dl=np.radians(((lon2-lon1+180.0)%360.0)-180.0)
    a=np.sin(dp/2.0)**2+np.cos(p1)*np.cos(p2)*np.sin(dl/2.0)**2
    return float(2*r*np.arcsin(np.sqrt(np.clip(a,0,1))))

def _bearing_deg(lat1, lon1, lat2, lon2):
    p1,p2=np.radians(lat1),np.radians(lat2)
    dl=np.radians(((lon2-lon1+180.0)%360.0)-180.0)
    y=np.sin(dl)*np.cos(p2)
    x=np.cos(p1)*np.sin(p2)-np.sin(p1)*np.cos(p2)*np.cos(dl)
    return float((np.degrees(np.arctan2(y,x))+360.0)%360.0)

@app.get("/api/region-tracking")
def region_tracking(channel: str="IR1", percentile: float=65.0, polarity: str="bright",
                    min_area: int=80, max_distance_km: float=250.0):
    """Associate segmented image regions across the three historical timestamps.
    Greedy geographic-centroid matching; candidate tracks are not cloud-object identity."""
    if channel not in ("IR1","WV","SWIR"):
        raise HTTPException(400,"channel must be IR1, WV or SWIR")
    if not 5 <= percentile <= 95 or polarity not in ("bright","dark"):
        raise HTTPException(400,"Invalid segmentation settings")
    if not 10 <= min_area <= 10000 or not 25 <= max_distance_km <= 1000:
        raise HTTPException(400,"Invalid minimum area or maximum match distance")
    epochs=sorted({x["timestamp_utc"] for x in MANIFEST})
    key=(channel,float(percentile),polarity,int(min_area),float(max_distance_km))
    if key in TRACK_CACHE:
        return TRACK_CACHE[key]
    observations=[]
    for ts in epochs:
        item=next((x for x in MANIFEST if x["timestamp_utc"]==ts and x["channel"]==channel),None)
        if item is None: continue
        seg=segment_cloud_regions(item["id"],percentile,polarity,min_area)
        nodes=[]
        for r in seg["components"]:
            if r["latitude"] is None or r["longitude"] is None: continue
            nodes.append({
                "region_id":int(r["id"]),"pixel_area":int(r["pixel_area"]),
                "mean_dn":float(r["mean_dn"]),"centroid_x":float(r["centroid_x"]),
                "centroid_y":float(r["centroid_y"]),"latitude":float(r["latitude"]),
                "longitude":float(r["longitude"]),"timestamp_utc":ts,"image_id":item["id"]
            })
        observations.append({"timestamp_utc":ts,"image_id":item["id"],"regions":nodes})
    tracks=[]
    next_track_id=1
    if observations:
        for node in observations[0]["regions"]:
            tracks.append({"track_id":next_track_id,"nodes":[node],"status":"started"});next_track_id+=1
    pair_summaries=[]
    for oi in range(1,len(observations)):
        prev_obs,cur_obs=observations[oi-1],observations[oi]
        prev_nodes=[t["nodes"][-1] for t in tracks if t["nodes"][-1]["timestamp_utc"]==prev_obs["timestamp_utc"]]
        cur_nodes=cur_obs["regions"]
        candidates=[]
        for ti,track in enumerate(tracks):
            if not track["nodes"] or track["nodes"][-1]["timestamp_utc"]!=prev_obs["timestamp_utc"]: continue
            a=track["nodes"][-1]
            for ci,b in enumerate(cur_nodes):
                dist=_haversine_km(a["latitude"],a["longitude"],b["latitude"],b["longitude"])
                ratio=(b["pixel_area"]+1)/(a["pixel_area"]+1)
                if dist<=max_distance_km and 0.20<=ratio<=5.0:
                    # Distance dominates; area similarity breaks close ties.
                    score=dist + 18.0*abs(np.log(ratio))
                    candidates.append((score,dist,ti,ci))
        candidates.sort(key=lambda x:x[0])
        used_t=set();used_c=set();matched=0
        for score,dist,ti,ci in candidates:
            if ti in used_t or ci in used_c: continue
            a=tracks[ti]["nodes"][-1];b=cur_nodes[ci]
            dt_minutes=(int(cur_obs["timestamp_utc"][9:11])*60+int(cur_obs["timestamp_utc"][11:13]))-(int(prev_obs["timestamp_utc"][9:11])*60+int(prev_obs["timestamp_utc"][11:13]))
            if dt_minutes<=0: dt_minutes=15.0
            tracks[ti]["nodes"].append(b);tracks[ti]["status"]="continued"
            b["displacement_km"]=round(dist,2);b["bearing_deg"]=round(_bearing_deg(a["latitude"],a["longitude"],b["latitude"],b["longitude"]),1)
            b["apparent_speed_kmh"]=round(dist/(dt_minutes/60.0),2)
            b["area_change_percent"]=round((b["pixel_area"]-a["pixel_area"])/max(a["pixel_area"],1)*100.0,1)
            b["match_distance_km"]=round(dist,2)
            b["match_score"]=round(float(score),2)
            used_t.add(ti);used_c.add(ci);matched+=1
        for ci,node in enumerate(cur_nodes):
            if ci not in used_c:
                tracks.append({"track_id":next_track_id,"nodes":[node],"status":"new"});next_track_id+=1
        continued_track_ids={ti for ti in used_t}
        pair_summaries.append({
            "from_timestamp":prev_obs["timestamp_utc"],"to_timestamp":cur_obs["timestamp_utc"],
            "previous_regions":len(prev_nodes),"current_regions":len(cur_nodes),
            "matched_tracks":matched,"new_regions":len(cur_nodes)-matched,
            "disappeared_regions":len(prev_nodes)-matched
        })
    # A track is considered persistent only if it has nodes in all three available observations.
    for track in tracks:
        track["observations_present"]=len(track["nodes"])
        track["status"]="persistent" if len(track["nodes"])==len(observations) else ("continued" if len(track["nodes"])>1 else "single-observation")
        for node in track["nodes"]:
            node["track_id"]=track["track_id"]
    result={
        "channel":channel,"percentile":float(percentile),"polarity":polarity,"minimum_area_pixels":int(min_area),
        "maximum_match_distance_km":float(max_distance_km),"observations":observations,
        "pair_summaries":pair_summaries,"tracks":tracks,
        "summary":{"observation_count":len(observations),"region_counts":[len(o["regions"]) for o in observations],
                   "track_count":len(tracks),"persistent_tracks":sum(1 for t in tracks if len(t["nodes"])==len(observations)),
                   "multi_observation_tracks":sum(1 for t in tracks if len(t["nodes"])>1),
                   "single_observation_tracks":sum(1 for t in tracks if len(t["nodes"])==1)},
        "method":"Greedy one-to-one matching of segmented-region geographic centroids between consecutive observations. Candidates are constrained by maximum centroid distance and broad area-ratio limits; nearest candidates are assigned first.",
        "limitations":["Tracks are candidate associations of thresholded image regions, not verified cloud-object identities","Centroid proximity can join unrelated regions or split one evolving region","No optical-flow, cloud-height, parallax, or meteorological motion correction is applied","Apparent speed and bearing describe centroid displacement only"]
    }
    TRACK_CACHE[key]=result
    return result

@app.get("/api/region-context/{image_id}.png")
def region_context_image(
    image_id: str, latitude: float, longitude: float, radius: int = 32,
    source_id: str | None = None, region_id: int | None = None,
    percentile: float = 65.0, polarity: str = "bright", min_area: int = 80,
):
    """Render every channel on the same geographic bounding box."""
    from scipy import ndimage
    from scipy.ndimage import map_coordinates
    from PIL import ImageDraw

    if not 5 <= radius <= 128:
        raise HTTPException(400, "radius must be between 5 and 128 pixels")
    item = get_item(image_id)
    dn = read_dn(item)
    boundary_geo = []

    # Recover the selected segmentation boundary in geographic coordinates.
    # These same coordinates are overlaid on every channel image.
    if source_id and region_id is not None:
        src_item = get_item(source_id)
        src_dn = read_dn(src_item)
        if not 5 <= percentile <= 95 or polarity not in ("bright", "dark") or not 10 <= min_area <= 10000:
            raise HTTPException(400, "Invalid segmentation settings for region outline")
        src_valid = (src_dn >= 1) & (src_dn <= 237)
        vals = src_dn[src_valid]
        if vals.size:
            threshold = float(np.percentile(vals, percentile if polarity == "bright" else 100-percentile))
            candidate = src_valid & ((src_dn >= threshold) if polarity == "bright" else (src_dn <= threshold))
            labels, count = ndimage.label(candidate, structure=np.ones((3,3), dtype=np.uint8))
            sizes = np.bincount(labels.ravel(), minlength=count+1)
            keep = np.flatnonzero(sizes >= int(min_area)); keep = keep[keep != 0]
            ordered = sorted(keep, key=lambda z: sizes[z], reverse=True)
            if 1 <= int(region_id) <= len(ordered):
                component = labels == ordered[int(region_id)-1]
                edge = component & ~ndimage.binary_erosion(component, structure=np.ones((3,3), dtype=bool), border_value=0)
                by, bx = np.where(edge)
                if len(bx) > 1000:
                    take = np.linspace(0, len(bx)-1, 1000).astype(int)
                    bx, by = bx[take], by[take]
                for px, py in zip(bx, by):
                    geo = pixel_to_latlon(float(px), float(py))
                    if geo is not None and np.isfinite(geo["latitude"]) and np.isfinite(geo["longitude"]):
                        boundary_geo.append((float(geo["latitude"]), float(geo["longitude"])))

    # Establish one fixed geographic window around the selected centroid.
    # The radius is measured in the reference image, then converted to lat/lon;
    # every target channel is sampled against this same geographic rectangle.
    cx, cy, visible_center = _source_pixel_from_latlon(float(latitude), float(longitude))
    if not bool(visible_center):
        raise HTTPException(422, "Selected geographic point is outside the visible Earth disk")
    corners = [
        pixel_to_latlon(float(cx-radius), float(cy-radius)),
        pixel_to_latlon(float(cx+radius), float(cy-radius)),
        pixel_to_latlon(float(cx-radius), float(cy+radius)),
        pixel_to_latlon(float(cx+radius), float(cy+radius)),
    ]
    corners = [g for g in corners if g is not None]
    if len(corners) < 4:
        raise HTTPException(422, "Could not establish geographic context bounds")
    south = min(g["latitude"] for g in corners)
    north = max(g["latitude"] for g in corners)
    # Unwrap longitude around the selected centroid to avoid a false 360-degree
    # extent when the footprint crosses the +/-180-degree representation seam.
    center_lon = float(longitude)
    corner_lons = [center_lon + ((g["longitude"]-center_lon+180.0) % 360.0)-180.0 for g in corners]
    west, east = min(corner_lons), max(corner_lons)
    if not all(np.isfinite(v) for v in (south, north, west, east)) or north <= south or east <= west:
        raise HTTPException(422, "Invalid geographic context bounds")

    # Sample target channel using a common lat/lon grid. Different source pixel
    # resolutions therefore do not change the geographic footprint in the panel.
    size = 256
    lat_axis = np.linspace(north, south, size, dtype=np.float64)
    lon_axis = np.linspace(west, east, size, dtype=np.float64)
    lon_grid, lat_grid = np.meshgrid(lon_axis, lat_axis)
    cols, rows, visible = _source_pixel_from_latlon(lat_grid, lon_grid)
    inside = (visible & np.isfinite(cols) & np.isfinite(rows) &
              (cols >= 0) & (rows >= 0) &
              (cols <= dn.shape[1]-1) & (rows <= dn.shape[0]-1))
    sampled = map_coordinates(dn.astype(np.float32), [rows, cols], order=1,
                              mode="constant", cval=0.0, prefilter=False)
    valid_source = (dn >= 1) & (dn <= 237)
    valid_sampled = map_coordinates(valid_source.astype(np.uint8), [rows, cols],
                                    order=0, mode="constant", cval=0,
                                    prefilter=False).astype(bool)
    valid = inside & valid_sampled
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    if np.any(valid):
        lo, hi = np.percentile(sampled[valid], [2, 98])
        if hi <= lo:
            lo, hi = float(sampled[valid].min()), float(sampled[valid].max())
        if hi > lo:
            stretched = np.clip((sampled-lo)*(255.0/(hi-lo)), 0, 255).astype(np.uint8)
        else:
            stretched = np.zeros((size, size), dtype=np.uint8)
        rgba[:,:,:3] = stretched[:,:,None]
        rgba[:,:,3] = valid.astype(np.uint8)*255
    canvas = Image.fromarray(rgba, "RGBA")
    background = Image.new("RGBA", (size,size), (245,247,248,255))
    background.alpha_composite(canvas)
    canvas = background

    if boundary_geo:
        draw = ImageDraw.Draw(canvas)
        for lat, lon in boundary_geo:
            lon = center_lon + ((lon-center_lon+180.0) % 360.0)-180.0
            ix = int(round((lon-west)/(east-west)*(size-1)))
            iy = int(round((north-lat)/(north-south)*(size-1)))
            if 0 <= ix < size and 0 <= iy < size:
                draw.ellipse((ix-2,iy-2,ix+2,iy+2),
                             fill=(255,65,45,255), outline=(255,255,255,255))
    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return Response(out.getvalue(), media_type="image/png",
                    headers={"Cache-Control":"no-store",
                             "X-Geo-Bounds":f"{south:.6f},{west:.6f},{north:.6f},{east:.6f}"})

@app.get("/api/temporal-difference/{from_id}/{to_id}")
def temporal_difference_stats(from_id: str, to_id: str):
    a, b = get_item(from_id), get_item(to_id)
    stats, _ = temporal_difference(a, b)
    return stats

@app.get("/api/temporal-difference-image/{from_id}/{to_id}.png")
def temporal_difference_png(from_id: str, to_id: str):
    a, b = get_item(from_id), get_item(to_id)
    _, png = temporal_difference(a, b)
    return Response(png, media_type="image/png", headers={"Cache-Control":"no-store"})



def _common_grid_for_pair(from_item, to_item, grid_width=1200):
    common_item = from_item if int(from_item["height"]) <= int(to_item["height"]) else to_item
    footprint = map_overlay(common_item, "dn", max_width=1000)
    (south, west), (north, east) = footprint["bounds"]
    if not all(math.isfinite(v) for v in (south, west, north, east)) or north <= south or east <= west:
        raise HTTPException(422, "Could not determine common geographic footprint")
    grid_height = max(1, int(round(grid_width * (north-south)/(east-west))))
    grid_height = min(grid_height, 1000)
    if grid_height == 1000:
        grid_width = max(1, int(round(grid_height*(east-west)/(north-south))))
    lon_axis=np.linspace(west,east,grid_width,dtype=np.float64)
    lat_axis=np.linspace(north,south,grid_height,dtype=np.float64)
    lon_grid,lat_grid=np.meshgrid(lon_axis,lat_axis)
    a,va,_=_sample_on_common_geographic_grid(from_item,lat_grid,lon_grid)
    b,vb,_=_sample_on_common_geographic_grid(to_item,lat_grid,lon_grid)
    return a,b,(va&vb),lat_grid,lon_grid

def _block_ncc(a, b, valid, patch=4, search=6, step=24):
    """Return candidate block matches plus explicit correlation-QC outcomes."""
    h, w = a.shape
    candidates = []
    rejected = {"insufficient_valid_area": 0, "low_texture": 0,
                "low_correlation": 0, "ambiguous_match": 0}
    for y in range(patch + search, h - patch - search, step):
        for x in range(patch + search, w - patch - search, step):
            sl = np.s_[y-patch:y+patch+1, x-patch:x+patch+1]
            if np.mean(valid[sl]) < 0.98:
                rejected["insufficient_valid_area"] += 1
                continue
            p = a[sl].astype(np.float32)
            p -= p.mean()
            ps = float(np.sqrt(np.mean(p*p)))
            if ps < 3.0:
                rejected["low_texture"] += 1
                continue
            best, second, best_xy = -1.0, -1.0, None
            for dy in range(-search, search+1):
                for dx in range(-search, search+1):
                    yy, xx = y+dy, x+dx
                    qsl = np.s_[yy-patch:yy+patch+1, xx-patch:xx+patch+1]
                    if np.mean(valid[qsl]) < 0.98:
                        continue
                    q = b[qsl].astype(np.float32)
                    q -= q.mean()
                    qs = float(np.sqrt(np.mean(q*q)))
                    if qs < 3.0:
                        continue
                    score = float(np.mean(p*q)/(ps*qs))
                    if score > best:
                        second, best, best_xy = best, score, (dx, dy)
                    elif score > second:
                        second = score
            if best_xy is None:
                rejected["low_texture"] += 1
                continue
            uniqueness = best-second
            if best < 0.55:
                rejected["low_correlation"] += 1
                continue
            if uniqueness < 0.02:
                rejected["ambiguous_match"] += 1
                continue
            candidates.append({"x": x, "y": y, "dx": best_xy[0], "dy": best_xy[1],
                               "ncc": best, "uniqueness": uniqueness})
    return candidates, rejected


def _spatial_vector_qc(candidates, step=24):
    """Reject isolated vectors inconsistent with their nearby vector field."""
    if len(candidates) < 4:
        return candidates, 0
    kept, rejected = [], 0
    radius2 = (1.6 * step) ** 2
    for v in candidates:
        neighbours = [n for n in candidates if n is not v and
                      (n["x"]-v["x"])**2 + (n["y"]-v["y"])**2 <= radius2]
        if len(neighbours) < 2:
            kept.append(v)
            continue
        dxs = np.asarray([n["dx"] for n in neighbours], dtype=float)
        dys = np.asarray([n["dy"] for n in neighbours], dtype=float)
        mdx, mdy = float(np.median(dxs)), float(np.median(dys))
        residuals = np.hypot(dxs-mdx, dys-mdy)
        mad = float(np.median(np.abs(residuals-np.median(residuals))))
        tolerance = max(2.5, 3.0 * 1.4826 * mad)
        if math.hypot(v["dx"]-mdx, v["dy"]-mdy) > tolerance:
            rejected += 1
        else:
            kept.append(v)
    return kept, rejected


def cloud_motion_product(from_item, to_item):
    if from_item["channel"] != to_item["channel"]:
        raise HTTPException(400, "Cloud-motion tracking requires matching spectral channels")
    a, b, valid, lat_grid, lon_grid = _common_grid_for_pair(from_item, to_item)
    a2, b2, v2 = a[::2, ::2], b[::2, ::2], valid[::2, ::2]
    candidates, rejected = _block_ncc(a2, b2, v2)
    moving_candidates = [v for v in candidates if v["dx"] != 0 or v["dy"] != 0]
    stationary = len(candidates) - len(moving_candidates)
    qc_moving, spatial_rejected = _spatial_vector_qc(moving_candidates)

    canvas = Image.fromarray(a2, "L").convert("RGB")
    from PIL import ImageDraw
    draw = ImageDraw.Draw(canvas)
    from datetime import datetime
    t0 = datetime.fromisoformat(from_item["timestamp_utc"].replace("Z", "+00:00"))
    t1 = datetime.fromisoformat(to_item["timestamp_utc"].replace("Z", "+00:00"))
    minutes = (t1-t0).total_seconds()/60.0
    accepted = []
    # The matching grid is regular in latitude/longitude. Convert each matched
    # displacement to a local geodesic distance using its actual grid coordinates.
    # This is still apparent image-texture motion, not atmospheric wind.
    earth_radius_km = 6371.0088
    grid_h, grid_w = lat_grid.shape
    lat_axis = lat_grid[:, 0]
    lon_axis = lon_grid[0, :]

    def _coordinate_at(grid_x, grid_y):
        gx = float(np.clip(grid_x, 0, grid_w - 1))
        gy = float(np.clip(grid_y, 0, grid_h - 1))
        x0, y0 = int(math.floor(gx)), int(math.floor(gy))
        x1, y1 = min(x0 + 1, grid_w - 1), min(y0 + 1, grid_h - 1)
        fx, fy = gx - x0, gy - y0
        lat0 = lat_axis[y0] * (1 - fy) + lat_axis[y1] * fy
        lon0 = lon_axis[x0] * (1 - fx) + lon_axis[x1] * fx
        return float(lat0), float(lon0)

    def _geodesic_motion(lat1, lon1, lat2, lon2):
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dp = p2 - p1
        dl = math.radians(((lon2 - lon1 + 180.0) % 360.0) - 180.0)
        aa = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        distance = 2 * earth_radius_km * math.asin(min(1.0, math.sqrt(max(0.0, aa))))
        yy = math.sin(dl) * math.cos(p2)
        xx = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
        bearing = (math.degrees(math.atan2(yy, xx)) + 360.0) % 360.0
        return distance, bearing

    for v in qc_moving:
        x, y, dx, dy = v["x"], v["y"], v["dx"], v["dy"]
        # Motion matcher runs on a 2x downsampled grid; convert to full-grid indices.
        start_lat, start_lon = _coordinate_at(x * 2, y * 2)
        end_lat, end_lon = _coordinate_at(x * 2 + dx * 2, y * 2 + dy * 2)
        distance_km, bearing_deg = _geodesic_motion(start_lat, start_lon, end_lat, end_lon)
        speed_kmh = distance_km / minutes * 60.0 if minutes > 0 else None
        # Confidence is a correlation-quality class, not a probability.
        confidence = "high" if v["ncc"] >= 0.75 and v["uniqueness"] >= 0.08 else "moderate"
        scale = 5.0
        x1, y1 = x + dx*scale, y + dy*scale
        draw.line((x, y, x1, y1), fill=(255, 72, 42), width=2)
        angle = math.atan2(dy, dx)
        head = 5
        p1 = (x1-head*math.cos(angle-0.55), y1-head*math.sin(angle-0.55))
        p2 = (x1-head*math.cos(angle+0.55), y1-head*math.sin(angle+0.55))
        draw.polygon([(x1, y1), p1, p2], fill=(255, 72, 42))
        dot = (40, 240, 220) if confidence == "high" else (255, 190, 55)
        draw.ellipse((x-2, y-2, x+2, y+2), fill=dot)
        accepted.append({"grid_x": int(x*2), "grid_y": int(y*2),
                         "dx_grid_pixels": round(dx*2, 2), "dy_grid_pixels": round(dy*2, 2),
                         "distance_km": round(distance_km, 3),
                         "speed_kmh": round(speed_kmh, 3) if speed_kmh is not None else None,
                         "bearing_deg": round(bearing_deg, 1),
                         "start_latitude_deg": round(start_lat, 5),
                         "start_longitude_deg": round(start_lon, 5),
                         "end_latitude_deg": round(end_lat, 5),
                         "end_longitude_deg": round(end_lon, 5),
                         "ncc": round(v["ncc"], 3), "uniqueness": round(v["uniqueness"], 3),
                         "confidence": confidence})
    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True)
    shifts = [math.hypot(v["dx"], v["dy"])*2 for v in qc_moving]
    # Only high-confidence vectors contribute to the headline physical summaries.
    # Moderate-confidence vectors remain visible and are reported separately, but
    # are excluded from headline speed, distance and bearing statistics.
    high_confidence = [v for v in accepted if v["confidence"] == "high"]
    all_distances = [v["distance_km"] for v in accepted]
    all_speeds = [v["speed_kmh"] for v in accepted if v["speed_kmh"] is not None]
    distances = [v["distance_km"] for v in high_confidence]
    speeds = [v["speed_kmh"] for v in high_confidence if v["speed_kmh"] is not None]
    # Circular mean bearing avoids the 359°/1° arithmetic-mean failure.
    if high_confidence:
        bearing_sin = float(np.mean([math.sin(math.radians(v["bearing_deg"])) for v in high_confidence]))
        bearing_cos = float(np.mean([math.cos(math.radians(v["bearing_deg"])) for v in high_confidence]))
        mean_bearing = (math.degrees(math.atan2(bearing_sin, bearing_cos)) + 360.0) % 360.0
    else:
        mean_bearing = None
    mean_ncc = float(np.mean([v["ncc"] for v in qc_moving])) if qc_moving else None
    stats = {
        "from_timestamp_utc": from_item["timestamp_utc"], "to_timestamp_utc": to_item["timestamp_utc"],
        "channel": from_item["channel"], "time_interval_minutes": round(minutes, 3),
        "algorithm": "Sparse block matching using normalized cross-correlation on a 2× downsampled common geographic DN grid, with correlation and local spatial-consistency QC",
        "candidate_blocks_tested": len(candidates) + sum(rejected.values()),
        "candidate_matches": len(candidates), "moving_candidates_before_spatial_qc": len(moving_candidates),
        "stationary_matches": stationary,
        "accepted_vectors": len(accepted), "spatially_rejected_vectors": spatial_rejected,
        "mean_ncc": round(mean_ncc, 3) if mean_ncc is not None else None,
        "median_displacement_grid_pixels": round(float(np.median(shifts)), 3) if shifts else None,
        "summary_population": "high-confidence vectors only",
        "summary_vector_count": len(high_confidence),
        "median_apparent_displacement_km": round(float(np.median(distances)), 3) if distances else None,
        "median_apparent_speed_kmh": round(float(np.median(speeds)), 3) if speeds else None,
        "mean_apparent_speed_kmh": round(float(np.mean(speeds)), 3) if speeds else None,
        "mean_apparent_bearing_deg": round(mean_bearing, 1) if mean_bearing is not None else None,
        "all_accepted_median_apparent_displacement_km": round(float(np.median(all_distances)), 3) if all_distances else None,
        "all_accepted_median_apparent_speed_kmh": round(float(np.median(all_speeds)), 3) if all_speeds else None,
        "distance_method": "Haversine distance on the common geographic latitude/longitude grid (spherical Earth radius 6371.0088 km)",
        "confidence_counts": {"high": sum(v["confidence"] == "high" for v in accepted),
                              "moderate": sum(v["confidence"] == "moderate" for v in accepted)},
        "rejected_by_qc": {**rejected, "spatial_inconsistency": spatial_rejected},
        "rejection_totals": {
            "correlation_or_input_blocks": int(sum(rejected.values())),
            "spatially_inconsistent_vectors": int(spatial_rejected),
            "all_rejected_blocks_or_vectors": int(sum(rejected.values()) + spatial_rejected)
        },
        "qc": {"minimum_ncc": 0.55, "minimum_peak_uniqueness": 0.02,
               "spatial_consistency": "Local median vector check; isolated points with fewer than two neighbours are retained",
               "confidence_definition": "High/moderate correlation-quality categories; not calibrated probabilities"},
        "vectors": accepted,
        "interpretation": "Vectors show non-zero apparent displacement of reconstructed image texture. They are not atmospheric wind or validated atmospheric motion vectors.",
        "limitations": ["Reconstructed grayscale DN is not verified calibrated radiance or temperature.",
                        "Correlation can fail in uniform cloud, changing cloud morphology, and low-texture regions.",
                        "Navigation-based common-grid sampling is used; cloud-top parallax is not corrected.",
                        "No independent feature-height assignment or operational AMV quality control is applied.",
                        "Only three timestamps are available; these are two separate 15-minute pair comparisons.",
                        "Headline speed, distance and bearing summaries use high-confidence vectors only; moderate-confidence vectors are visualized but excluded from those summaries.",
                        "Speed and distance are apparent image-texture displacement on the geographic grid, not atmospheric wind.",
                        "The geographic grid uses a spherical Earth distance approximation; no cloud-height/parallax correction is applied.",
                        "Vector arrows are visually enlarged for readability and are not drawn to geographic scale."]}
    return stats, buf.getvalue()

@app.get("/api/cloud-motion/{from_id}/{to_id}")
def cloud_motion_stats(from_id: str,to_id: str):
    a,b=get_item(from_id),get_item(to_id)
    stats,_=cloud_motion_product(a,b)
    return stats

@app.get("/api/cloud-motion-image/{from_id}/{to_id}.png")
def cloud_motion_png(from_id: str,to_id: str):
    a,b=get_item(from_id),get_item(to_id)
    _,png=cloud_motion_product(a,b)
    return Response(png,media_type="image/png",headers={"Cache-Control":"no-store"})

@app.get("/api/cloud-motion-audit/{from_id}/{to_id}/{vector_index}.png")
def cloud_motion_audit_patch(from_id: str, to_id: str, vector_index: int):
    """Return the source and matched target patches for one accepted vector."""
    from PIL import ImageDraw
    a_item, b_item = get_item(from_id), get_item(to_id)
    stats, _ = cloud_motion_product(a_item, b_item)
    vectors = stats["vectors"]
    if vector_index < 0 or vector_index >= len(vectors):
        raise HTTPException(404, "Vector index is outside the accepted-vector list")
    vector = vectors[vector_index]
    a, b, valid, _, _ = _common_grid_for_pair(a_item, b_item)
    a2, b2, v2 = a[::2, ::2], b[::2, ::2], valid[::2, ::2]
    # The matcher uses 9x9 patches (patch radius 4) on the 2x downsampled grid.
    radius = 4
    sx, sy = int(vector["grid_x"] // 2), int(vector["grid_y"] // 2)
    dx, dy = int(round(vector["dx_grid_pixels"] / 2)), int(round(vector["dy_grid_pixels"] / 2))
    tx, ty = sx + dx, sy + dy
    def crop_with_context(array, cx, cy):
        x0, x1 = max(0, cx-radius), min(array.shape[1], cx+radius+1)
        y0, y1 = max(0, cy-radius), min(array.shape[0], cy+radius+1)
        crop = Image.fromarray(array[y0:y1, x0:x1].astype(np.uint8), "L")
        canvas = Image.new("L", (9, 9), 0)
        canvas.paste(crop, (x0-(cx-radius), y0-(cy-radius)))
        return canvas.resize((180, 180), Image.Resampling.NEAREST)
    left, right = crop_with_context(a2, sx, sy), crop_with_context(b2, tx, ty)
    out = Image.new("RGB", (400, 226), (15, 23, 34))
    out.paste(left.convert("RGB"), (10, 30))
    out.paste(right.convert("RGB"), (210, 30))
    draw = ImageDraw.Draw(out)
    draw.text((10, 8), "SOURCE PATCH", fill=(150, 195, 255))
    draw.text((210, 8), "MATCHED TARGET PATCH", fill=(150, 195, 255))
    draw.rectangle((9, 29, 190, 210), outline=(40, 240, 220), width=2)
    draw.rectangle((209, 29, 390, 210), outline=(255, 190, 55), width=2)
    draw.text((10, 214), f"grid ({vector['grid_x']}, {vector['grid_y']})", fill=(220, 230, 240))
    draw.text((210, 214), f"shift ({vector['dx_grid_pixels']}, {vector['dy_grid_pixels']}) px", fill=(220, 230, 240))
    buf = io.BytesIO()
    out.save(buf, format="PNG", optimize=True)
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control":"no-store"})


@app.get("/api/cloud-motion-export/{from_id}/{to_id}.csv")
def cloud_motion_export(from_id: str, to_id: str):
    """Export every accepted apparent-displacement vector, including QC metadata."""
    a, b = get_item(from_id), get_item(to_id)
    stats, _ = cloud_motion_product(a, b)
    fields = ["channel", "from_timestamp_utc", "to_timestamp_utc", "time_interval_minutes",
              "grid_x", "grid_y", "dx_grid_pixels", "dy_grid_pixels",
              "start_latitude_deg", "start_longitude_deg", "end_latitude_deg", "end_longitude_deg",
              "distance_km", "speed_kmh", "bearing_deg", "ncc", "uniqueness", "confidence"]
    output = io.StringIO(newline="")
    writer = __import__("csv").DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for vector in stats["vectors"]:
        writer.writerow({"channel": stats["channel"],
                         "from_timestamp_utc": stats["from_timestamp_utc"],
                         "to_timestamp_utc": stats["to_timestamp_utc"],
                         "time_interval_minutes": stats["time_interval_minutes"], **vector})
    filename = f"COMS1_{stats['channel']}_apparent_displacement_{from_id}_to_{to_id}.csv"
    return Response(output.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "Cache-Control": "no-store"})


@app.get("/api/intelligence/{image_id}")
def atmospheric_intelligence(image_id: str, x: int | None = None, y: int | None = None,
                             from_id: str | None = None, to_id: str | None = None,
                             radius: int = 36):
    """Experimental image-derived indicators; explicitly not a forecast or warning."""
    from datetime import datetime
    item = get_item(image_id)
    if item["channel"] != "IR1":
        raise HTTPException(400, "Select an IR1 image for point-based thermal-proxy analysis")
    dn, temp, valid = calibrated(item)
    h, w = dn.shape
    px = int(np.clip(w // 2 if x is None else x, 0, w - 1))
    py = int(np.clip(h // 2 if y is None else y, 0, h - 1))
    geo = pixel_to_latlon(px, py)
    if geo is None:
        raise HTTPException(422, "Selected pixel is outside the visible Earth disk")
    radius = int(np.clip(radius, 8, 100))

    def local_stats(target):
        arr_dn, arr_temp, arr_valid = calibrated(target)
        col, row, visible = _source_pixel_from_latlon(geo["latitude"], geo["longitude"])
        if not bool(visible) or not np.isfinite(col) or not np.isfinite(row):
            return {"available": False}
        cx, cy = int(round(float(col))), int(round(float(row)))
        x0, x1 = max(0, cx-radius), min(arr_dn.shape[1], cx+radius+1)
        y0, y1 = max(0, cy-radius), min(arr_dn.shape[0], cy+radius+1)
        if x1 <= x0 or y1 <= y0:
            return {"available": False}
        vv = arr_valid[y0:y1, x0:x1]
        vals = arr_temp[y0:y1, x0:x1][vv]
        dvals = arr_dn[y0:y1, x0:x1][vv]
        if vals.size < 20:
            return {"available": False, "valid_pixels": int(vals.size)}
        cold = vals < 235.0
        cold_pct = float(np.mean(cold) * 100)
        # This is an indicator score, not a calibrated precipitation probability.
        score = float(np.clip(cold_pct * 0.75 + np.clip((np.percentile(vals, 75)-220)/35, 0, 1)*25, 0, 100))
        category = "Elevated" if score >= 60 else ("Watch" if score >= 30 else "Limited")
        return {"available": True, "valid_pixels": int(vals.size),
                "cold_proxy_fraction_percent": round(cold_pct, 2),
                "median_lut_temperature_c": round(float(np.median(vals)-273.15), 2),
                "mean_dn": round(float(np.mean(dvals)), 2),
                "indicator_score": round(score, 1), "category": category,
                "method": "Local fraction of provisional IR1 LUT pixels below 235 K plus a bounded local temperature-distribution term"}

    current = local_stats(item)
    epochs = sorted({z["timestamp_utc"] for z in MANIFEST})
    history = []
    for ts in epochs:
        obs = next((z for z in MANIFEST if z["channel"] == "IR1" and z["timestamp_utc"] == ts), None)
        if obs:
            q = local_stats(obs)
            history.append({"timestamp_utc": ts, **q})
    trend = "Insufficient observations"
    if len([q for q in history if q.get("available")]) >= 2:
        seq = [q["cold_proxy_fraction_percent"] for q in history if q.get("available")]
        delta = seq[-1] - seq[0]
        trend = "Increasing cold-pixel proxy" if delta > 5 else ("Decreasing cold-pixel proxy" if delta < -5 else "No clear change")

    motion = None
    if from_id and to_id:
        a, b = get_item(from_id), get_item(to_id)
        if a["channel"] == "IR1" and b["channel"] == "IR1":
            stats, _ = cloud_motion_product(a, b)
            motion = {k: stats[k] for k in ("accepted_vectors", "summary_vector_count", "mean_apparent_bearing_deg",
                      "median_apparent_speed_kmh", "median_apparent_displacement_km", "confidence_counts", "interpretation")}
            motion["vectors"] = stats["vectors"]

    # Spatial hotspot candidates: coarse cells with elevated cold-pixel proxy.
    latest = next(z for z in MANIFEST if z["channel"] == "IR1" and z["timestamp_utc"] == epochs[-1])
    ld, lt, lv = calibrated(latest)
    hotspots = []
    tile = 96
    for yy in range(0, ld.shape[0], tile):
        for xx in range(0, ld.shape[1], tile):
            sl = (slice(yy, min(yy+tile, ld.shape[0])), slice(xx, min(xx+tile, ld.shape[1])))
            mask = lv[sl]
            n = int(mask.sum())
            if n < 500:
                continue
            tv = lt[sl][mask]
            cold_pct = float(np.mean(tv < 235.0)*100)
            if cold_pct < 12:
                continue
            center = pixel_to_latlon(xx + (sl[1].stop-xx)/2, yy + (sl[0].stop-yy)/2)
            if center is None:
                continue
            score = float(np.clip(cold_pct, 0, 100))
            hotspots.append({"latitude": round(center["latitude"], 4), "longitude": round(center["longitude"], 4),
                             "score": round(score, 1), "category": "Elevated image indicator" if score >= 35 else "Watch",
                             "cold_proxy_fraction_percent": round(cold_pct, 1), "valid_pixels": n,
                             "timestamp_utc": latest["timestamp_utc"]})
    hotspots.sort(key=lambda q: q["score"], reverse=True)
    return {"image_id": image_id, "timestamp_utc": item["timestamp_utc"],
            "selected_pixel": {"x": px, "y": py, **geo}, "radius_pixels": radius,
            "precipitation_assessment": current, "temporal_history": history, "trend": trend,
            "motion": motion, "hotspots": hotspots[:30],
            "scope": "Experimental satellite-image indicators only. Not precipitation probability, rainfall rate, wind, a forecast, or an official hazard warning.",
            "limitations": ["Only three historical observations spanning about 30 minutes are available.",
                "IR1 LUT calibration is provisional because original DN preservation is unverified.",
                "The below-235 K fraction is a cold-pixel proxy, not cloud density or measured rainfall.",
                "Cloud motion is apparent image-texture displacement, not surface wind.",
                "Hotspots are coarse image-derived indicators and have not been validated against radar, gauges, or disaster records."]}


@app.get("/api/metrics/{image_id}")
def metrics(image_id: str):
    item = get_item(image_id)
    dn, temp, valid = calibrated(item)
    vals = temp[valid]
    if vals.size == 0:
        raise HTTPException(422, "No valid calibrated pixels in this image")
    result = {
        "image_id": image_id, "channel": item["channel"], "timestamp_utc": item["timestamp_utc"],
        "valid_pixel_count": int(vals.size), "unclassified_dn0_count": int(np.count_nonzero(dn == 0)),
        "invalid_dn238_255_count": int(np.count_nonzero(dn >= 238)),
        "brightness_temperature_K": {
            "minimum": round(float(vals.min()), 2), "maximum": round(float(vals.max()), 2),
            "mean": round(float(vals.mean()), 2), "median": round(float(np.median(vals)), 2)
        },
        "cold_pixel_threshold_K": 235.0 if item["channel"] == "IR1" else None,
        "cold_pixel_fraction_percent": round(float(np.count_nonzero(vals < 235.0) / vals.size * 100), 3)
            if item["channel"] == "IR1" else None,
         "calibration_status":"PROVISIONAL_UNVERIFIED",
        "source_encoding_note":"Analysis uses the supplied reconstructed 8-bit grayscale PNG. The original LRIT-to-PNG decoding provenance and preservation of original digital counts have not been independently verified.",
        "interpretation":"Provisional LUT-mapped pixel statistic. Do not treat as validated physical brightness temperature or infer humidity/surface temperature until source decoding and channel calibration are independently verified."
    }
    return result

@app.get("/api/product/{image_id}/brightness-temperature.png")
def brightness_product(image_id: str):
    item = get_item(image_id)
    _, temp, valid = calibrated(item)
    img = colorize_temperature(temp, valid)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control":"no-store"})
