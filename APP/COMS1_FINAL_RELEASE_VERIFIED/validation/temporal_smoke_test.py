"""Run from application root: python validation/temporal_smoke_test.py"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from PIL import Image
import io
import numpy as np
from backend.main import app, MANIFEST

client = TestClient(app)
for channel in ('IR1', 'WV', 'SWIR'):
    items = sorted((x for x in MANIFEST if x['channel'] == channel), key=lambda x: x['timestamp_utc'])
    for first, second in zip(items, items[1:]):
        pair = f"{first['id']}/{second['id']}"
        stats_response = client.get(f'/api/temporal-difference/{pair}')
        assert stats_response.status_code == 200, stats_response.text
        stats = stats_response.json()
        assert stats['valid_overlap_pixel_count'] > 0
        assert stats['common_grid_crs'] == 'EPSG:4326'
        assert stats['common_grid_width'] >= 300
        assert stats['common_grid_height'] > 0
        assert 0 < stats['valid_overlap_percent_of_grid'] <= 100
        assert stats['registration_status'] == 'COMMON_GEOGRAPHIC_GRID_NAVIGATION_BASED'
        assert stats['sampling'].startswith('Nearest neighbour')
        assert 'not calibrated radiance' in stats['units']
        image_response = client.get(f'/api/temporal-difference-image/{pair}.png')
        assert image_response.status_code == 200
        assert image_response.headers['content-type'] == 'image/png'
        assert image_response.content[:8] == b'\x89PNG\r\n\x1a\n'
        # Regression guard: negative DN changes must be neutral grey, not blue.
        rgb = np.asarray(Image.open(io.BytesIO(image_response.content)).convert('RGB'))
        valid = rgb.max(axis=2) > 0
        blue_dominant = valid & (rgb[:, :, 2] > rgb[:, :, 0] + 15) & (rgb[:, :, 2] > rgb[:, :, 1] + 15)
        assert not np.any(blue_dominant), f"Blue pixels remain in {channel} temporal difference"
        # Strict palette regression: no valid pixel may have a blue channel
        # brighter than red (including the zero-change neutral midpoint).
        assert not np.any(valid & (rgb[:, :, 2] > rgb[:, :, 0])), f"Blue tint remains in {channel} temporal difference"
        neutral = valid & (rgb[:, :, 0] == rgb[:, :, 1]) & (rgb[:, :, 1] == rgb[:, :, 2])
        orange = valid & (rgb[:, :, 0] > rgb[:, :, 1]) & (rgb[:, :, 1] > rgb[:, :, 2])
        assert np.any(neutral) and np.any(orange), "Expected neutral negative-change and orange positive-change pixels"
        print(f"PASS {channel}: {first['time']} → {second['time']} | {stats['common_grid_width']}×{stats['common_grid_height']} EPSG:4326 | {stats['valid_overlap_pixel_count']:,} valid pixels ({stats['valid_overlap_percent_of_grid']}%) | no blue palette")
print('PASS: all six adjacent-observation geographically registered comparisons.')
