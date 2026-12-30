"""Smoke test for candidate region tracking across all three channels."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.main import region_tracking

for channel in ("IR1","WV","SWIR"):
    result=region_tracking(channel=channel,percentile=65.0,polarity="bright",min_area=80,max_distance_km=250.0)
    assert result["summary"]["observation_count"] == 3
    assert len(result["pair_summaries"]) == 2
    assert len(result["observations"]) == 3
    assert result["summary"]["track_count"] == len(result["tracks"])
    for pair in result["pair_summaries"]:
        assert pair["matched_tracks"] + pair["new_regions"] == pair["current_regions"]
        assert pair["matched_tracks"] + pair["disappeared_regions"] == pair["previous_regions"]
    for track in result["tracks"]:
        assert 1 <= len(track["nodes"]) <= 3
        assert all(node["track_id"] == track["track_id"] for node in track["nodes"])
        for node in track["nodes"][1:]:
            assert node["displacement_km"] >= 0
            assert node["apparent_speed_kmh"] >= 0
    print(f"PASS {channel}: regions={result['summary']['region_counts']}, tracks={result['summary']['track_count']}, persistent={result['summary']['persistent_tracks']}")
