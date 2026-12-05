"""Shared helpers: polite cached HTTP, geometry along a route."""
import hashlib, json, math, os, time
import requests

UA = "RoadStorytellerPrototype/0.1 (https://github.com/98mbohra; personal non-commercial project)"
CACHE = os.path.join(os.path.dirname(__file__), "..", ".cache")
_session = requests.Session()
_session.headers["User-Agent"] = UA
_last = {}


SLOW_HOSTS = {"en.wikipedia.org": 4.0, "www.wikidata.org": 4.0}


def get_json(url, params=None, headers=None, min_interval=1.0, cache=True):
    """GET JSON with an on-disk cache (re-runs cost nothing) and per-host pacing."""
    key = hashlib.sha1(json.dumps([url, params], sort_keys=True).encode()).hexdigest()
    path = os.path.join(CACHE, key[:2], key + ".json")
    if cache and os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    host = url.split("/")[2]
    min_interval = max(min_interval, SLOW_HOSTS.get(host, 0))
    for attempt in range(8):
        wait = _last.get(host, 0) + min_interval - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.time()
        try:
            r = _session.get(url, params=params, headers=headers or {}, timeout=90)
        except (requests.ConnectionError, requests.Timeout) as e:
            print(f"    network error on {host} ({type(e).__name__}); retry {attempt + 1}")
            time.sleep(10 * 2 ** attempt)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            retry = r.headers.get("Retry-After", "")
            time.sleep(int(retry) if retry.isdigit() else min(600, 30 * 2 ** attempt))
            continue
        r.raise_for_status()
        data = r.json()
        break
    else:
        raise RuntimeError(f"giving up on {url}")
    if cache:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f)
    return data


R = 6371008.8


def haversine(a, b):
    """Metres between (lat, lon) points."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def bearing(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


class RouteIndex:
    """Project points onto a route polyline: distance along it, offset, side."""

    def __init__(self, route):
        self.pts = route["points"]  # [lat, lon, cum_m, cum_s]
        lat0 = sum(p[0] for p in self.pts) / len(self.pts)
        self.kx = R * math.cos(math.radians(lat0)) * math.pi / 180
        self.ky = R * math.pi / 180
        self.xy = [(p[1] * self.kx, p[0] * self.ky) for p in self.pts]
        # coarse grid of segment ids for fast lookup
        self.cell = 5000.0
        self.grid = {}
        for i in range(len(self.xy) - 1):
            (x1, y1), (x2, y2) = self.xy[i], self.xy[i + 1]
            for cx in range(int(min(x1, x2) // self.cell) - 1, int(max(x1, x2) // self.cell) + 2):
                for cy in range(int(min(y1, y2) // self.cell) - 1, int(max(y1, y2) // self.cell) + 2):
                    self.grid.setdefault((cx, cy), []).append(i)

    def project(self, lat, lon):
        """Nearest point on route -> dict(offset_m, along_m, along_s, side) or None if far."""
        x, y = lon * self.kx, lat * self.ky
        best = None
        for i in self.grid.get((int(x // self.cell), int(y // self.cell)), []):
            (x1, y1), (x2, y2) = self.xy[i], self.xy[i + 1]
            dx, dy = x2 - x1, y2 - y1
            L2 = dx * dx + dy * dy
            t = 0 if L2 == 0 else max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / L2))
            px, py = x1 + t * dx, y1 + t * dy
            d = math.hypot(x - px, y - py)
            if best is None or d < best[0]:
                cross = dx * (y - y1) - dy * (x - x1)  # >0 means left of travel
                best = (d, i, t, cross)
        if best is None:
            return None
        d, i, t, cross = best
        a, b = self.pts[i], self.pts[i + 1]
        return {
            "offset_m": round(d),
            "along_m": round(a[2] + t * (b[2] - a[2])),
            "along_s": round(a[3] + t * (b[3] - a[3])),
            "side": "left" if cross > 0 else "right",
        }
