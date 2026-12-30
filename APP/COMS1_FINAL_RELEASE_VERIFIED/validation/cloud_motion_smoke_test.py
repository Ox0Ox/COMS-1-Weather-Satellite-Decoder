"""Cloud-feature displacement API/QC smoke test; run from any directory with:
python validation/cloud_motion_smoke_test.py
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from backend.main import app, MANIFEST

client = TestClient(app)
pair_count = 0
for channel in ('IR1', 'WV', 'SWIR'):
    seq = sorted((x for x in MANIFEST if x['channel'] == channel),
                 key=lambda x: x['timestamp_utc'])
    assert len(seq) == 3, f'{channel}: expected the three declared timestamps'
    for a, b in zip(seq, seq[1:]):
        pair_count += 1
        pair = f"{a['id']}/{b['id']}"
        r = client.get(f'/api/cloud-motion/{pair}')
        assert r.status_code == 200, (channel, r.text)
        data = r.json()
        assert data['time_interval_minutes'] > 0
        assert data['accepted_vectors'] == len(data['vectors'])
        assert data['summary_vector_count'] == data['confidence_counts']['high']
        assert data['summary_population'] == 'high-confidence vectors only'
        assert data['interpretation'].startswith('Vectors show non-zero apparent displacement')
        assert data['confidence_counts']['high'] + data['confidence_counts']['moderate'] == data['accepted_vectors']

        # Headline distance/speed/bearing are intentionally based ONLY on high-
        # confidence vectors. Accepted moderate-only matches must not be mistaken
        # for a missing calculation or force a low-confidence headline statistic.
        if data['summary_vector_count']:
            high = [v for v in data['vectors'] if v['confidence'] == 'high']
            assert len(high) == data['summary_vector_count']
            assert data['median_apparent_displacement_km'] is not None
            assert data['median_apparent_speed_kmh'] is not None
            assert data['mean_apparent_bearing_deg'] is not None
            expected_speed = sorted(v['speed_kmh'] for v in high)
            mid = len(expected_speed) // 2
            expected_median = (expected_speed[mid] if len(expected_speed) % 2
                               else (expected_speed[mid-1] + expected_speed[mid]) / 2)
            assert abs(data['median_apparent_speed_kmh'] - expected_median) < 0.002
        else:
            assert data['median_apparent_displacement_km'] is None
            assert data['median_apparent_speed_kmh'] is None
            assert data['mean_apparent_bearing_deg'] is None

        for vector in data['vectors']:
            assert vector['distance_km'] >= 0 and vector['speed_kmh'] >= 0
            assert 0 <= vector['bearing_deg'] < 360
            assert vector['confidence'] in ('high', 'moderate')

        img = client.get(f'/api/cloud-motion-image/{pair}.png')
        assert img.status_code == 200 and img.headers['content-type'] == 'image/png'
        assert img.content[:8] == b'\x89PNG\r\n\x1a\n'
        export = client.get(f'/api/cloud-motion-export/{pair}.csv')
        assert export.status_code == 200, (channel, export.text)
        assert 'text/csv' in export.headers['content-type']
        assert 'attachment; filename=' in export.headers.get('content-disposition', '')
        import csv, io
        rows = list(csv.DictReader(io.StringIO(export.text)))
        assert len(rows) == data['accepted_vectors']
        required = {'channel', 'from_timestamp_utc', 'to_timestamp_utc', 'grid_x', 'grid_y',
                    'dx_grid_pixels', 'dy_grid_pixels', 'start_latitude_deg', 'start_longitude_deg',
                    'end_latitude_deg', 'end_longitude_deg', 'distance_km', 'speed_kmh',
                    'bearing_deg', 'ncc', 'uniqueness', 'confidence'}
        assert required.issubset(set(rows[0].keys()) if rows else set(next(csv.reader(io.StringIO(export.text)))))
        for row in rows:
            assert row['channel'] == channel
            assert row['confidence'] in ('high', 'moderate')
        print(f"PASS {channel}: {a['timestamp_utc']} -> {b['timestamp_utc']} | "
              f"{data['accepted_vectors']} vectors ({data['confidence_counts']['high']} high, "
              f"{data['confidence_counts']['moderate']} moderate) | "
              f"high-confidence median apparent speed {data['median_apparent_speed_kmh']} km/h")

assert pair_count == 6
print('PASS: all six apparent-displacement pairs, confidence accounting, summary population, and PNG endpoints.')
