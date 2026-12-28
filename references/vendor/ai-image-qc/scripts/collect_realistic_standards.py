#!/usr/bin/env python3
"""
Collect realistic scene reference images from Pexels API and generate scene_standards_realistic.json.

Usage:
    python3 collect_realistic_standards.py --api-key <PEXELS_API_KEY> --output-dir ./collected_images --references-dir ../references

Requires: pip install pillow numpy
Pexels API Key: https://www.pexels.com/api/ (free, 200 req/hr)
"""

import argparse
import json
import os
import sys
import time
import numpy as np
from pathlib import Path

# Add parent dir to path so we can import extract_params from main.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from main import extract_params


# 6-axis search keywords mapping
# Each entry: (category_tag, pexels_search_query)
# We construct combinations to cover all scene types
SCENE_QUERIES = {
    "夜": ["night dark", "night city", "night scene"],
    "暮": ["sunset golden hour", "dusk twilight", "sunset landscape"],
    "暖": ["warm light indoor", "warm cozy room", "warm sunlight"],
    "冷": ["cold winter", "cool blue tone", "overcast day"],
    "高饱": ["colorful vibrant", "vivid colors", "bright saturated"],
    "低饱": ["muted pastel", "desaturated moody", "neutral tones"],
    "高对": ["high contrast dramatic", "dramatic lighting", "strong shadows"],
    "低对": ["soft light flat", "diffused lighting", "overcast soft"],
    "有天": ["sky outdoor", "open sky", "landscape horizon"],
    "无天": ["indoor no sky", "close up detail", "interior room"],
    "内": ["indoor interior", "inside room", "home interior"],
    "外": ["outdoor landscape", "exterior street", "nature outdoor"],
}

# Full 6-axis combinations (same as animation standards)
# We sample the most common combos to keep collection manageable
PRIORITY_COMBOS = [
    # (name_suffix, categories, search_query)
    ("夜-暖-高饱-高对-无天-外", ["夜", "暖", "高饱", "高对", "无天", "外"], "night warm vibrant dramatic outdoor"),
    ("夜-暖-高饱-高对-无天-内", ["夜", "暖", "高饱", "高对", "无天", "内"], "night warm vibrant indoor"),
    ("夜-冷-低饱-低对-有天-外", ["夜", "冷", "低饱", "低对", "有天", "外"], "night cold muted overcast sky"),
    ("白-暖-高饱-高对-有天-外", ["暖", "高饱", "高对", "有天", "外"], "sunny vibrant dramatic sky outdoor"),
    ("白-暖-低饱-低对-有天-外", ["暖", "低饱", "低对", "有天", "外"], "warm soft pastel sky landscape"),
    ("白-冷-低饱-低对-有天-外", ["冷", "低饱", "低对", "有天", "外"], "cold overcast muted sky outdoor"),
    ("白-冷-高饱-高对-有天-外", ["冷", "高饱", "高对", "有天", "外"], "cool vivid dramatic sky"),
    ("白-暖-高饱-高对-无天-内", ["暖", "高饱", "高对", "无天", "内"], "warm vibrant indoor dramatic light"),
    ("白-暖-低饱-低对-无天-内", ["暖", "低饱", "低对", "无天", "内"], "soft warm interior cozy"),
    ("白-冷-低饱-低对-无天-内", ["冷", "低饱", "低对", "无天", "内"], "cool neutral interior minimal"),
    ("暮-暖-低饱-低对-有天-外", ["暮", "暖", "低饱", "低对", "有天", "外"], "golden hour warm soft sky"),
    ("暮-冷-低饱-低对-有天-外", ["暮", "冷", "低饱", "低对", "有天", "外"], "twilight cool muted sky"),
    ("夜-暖-低饱-低对-无天-内", ["夜", "暖", "低饱", "低对", "无天", "内"], "night warm dim interior"),
    ("夜-冷-低饱-低对-无天-内", ["夜", "冷", "低饱", "低对", "无天", "内"], "night cold dark interior"),
    ("白-暖-高饱-低对-有天-外", ["暖", "高饱", "低对", "有天", "外"], "bright warm pastel sky outdoor"),
    ("白-冷-高饱-低对-无天-外", ["冷", "高饱", "低对", "无天", "外"], "cool colorful soft outdoor closeup"),
]


def fetch_pexels(api_key, query, per_page=15, page=1):
    """Fetch photos from Pexels API."""
    from coze_workload_identity import requests as coze_requests
    base_url = "https://api.pexels.com/v1/search"
    headers = {"Authorization": api_key}
    params = {"query": query, "per_page": per_page, "page": page}
    resp = coze_requests.get(base_url, headers=headers, params=params, timeout=30)
    if resp.status_code == 200:
        return resp.json()
    else:
        print(f"  API error {resp.status_code}: {resp.text[:200]}")
        return None


def download_image(url, save_path):
    """Download image from URL."""
    from coze_workload_identity import requests as coze_requests
    resp = coze_requests.get(url, timeout=30)
    if resp.status_code == 200:
        with open(save_path, 'wb') as f:
            f.write(resp.content)
        return True
    return False


def collect_and_analyze(api_key, output_dir, references_dir, images_per_combo=50):
    """Main collection pipeline."""
    os.makedirs(output_dir, exist_ok=True)
    
    # Track rate limiting: 200 req/hr for Pexels
    request_count = 0
    max_requests_per_hour = 180  # leave margin
    start_time = time.time()
    
    all_results = {}  # combo_name -> list of params dicts
    
    for idx, (combo_name, categories, search_query) in enumerate(PRIORITY_COMBOS):
        combo_id = f"RS-{idx+1:03d}"
        print(f"\n[{idx+1}/{len(PRIORITY_COMBOS)}] {combo_id}: {combo_name}")
        print(f"  Query: {search_query}")
        
        combo_dir = os.path.join(output_dir, combo_id)
        os.makedirs(combo_dir, exist_ok=True)
        
        params_list = []
        pages_needed = max(1, images_per_combo // 15)
        
        for page in range(1, pages_needed + 1):
            # Rate limit check
            if request_count >= max_requests_per_hour:
                elapsed = time.time() - start_time
                if elapsed < 3600:
                    wait_time = 3600 - elapsed + 10
                    print(f"  Rate limit reached, waiting {wait_time:.0f}s...")
                    time.sleep(wait_time)
                    request_count = 0
                    start_time = time.time()
            
            data = fetch_pexels(api_key, search_query, per_page=15, page=page)
            request_count += 1
            
            if not data or "photos" not in data:
                print(f"  No photos returned for page {page}")
                break
            
            for photo in data["photos"]:
                img_url = photo["src"]["medium"]  # 350px wide, good enough for analysis
                img_path = os.path.join(combo_dir, f"{photo['id']}.jpg")
                
                if not os.path.exists(img_path):
                    if download_image(img_url, img_path):
                        # Small delay to be polite
                        time.sleep(0.1)
                    else:
                        continue
                
                # Extract params
                try:
                    params = extract_params(img_path)
                    if "error" not in params:
                        params_list.append(params)
                except Exception as e:
                    print(f"  Error processing {photo['id']}: {e}")
                    continue
            
            print(f"  Page {page}: {len(data['photos'])} photos, total params={len(params_list)}")
            
            if len(params_list) >= images_per_combo:
                break
        
        if params_list:
            all_results[combo_id] = {
                "name_zh": combo_name,
                "combo_key": "-".join(categories),
                "categories": categories,
                "frame_count": len(params_list),
                "params": _compute_stats(params_list),
            }
            print(f"  ✅ Collected {len(params_list)} images, stats computed")
        else:
            print(f"  ⚠️ No valid images collected")
    
    # Generate JSON
    output = {"scene_standards": all_results}
    output_path = os.path.join(references_dir, "scene_standards_realistic.json")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    
    print(f"\n✅ Generated {output_path}")
    print(f"   Total scene types: {len(all_results)}")
    print(f"   Total images analyzed: {sum(v['frame_count'] for v in all_results.values())}")
    
    return output_path


def _compute_stats(params_list):
    """Compute median/min/max for each parameter across collected images."""
    if not params_list:
        return {}
    
    keys = [
        "color_temp_ratio", "avg_brightness", "avg_saturation",
        "contrast", "sky_ratio", "ground_ratio", "horizon_ratio",
        "night_score", "indoor_score"
    ]
    
    stats = {}
    for key in keys:
        values = [p[key] for p in params_list if key in p]
        if values:
            arr = np.array(values)
            stats[key] = {
                "median": round(float(np.median(arr)), 3),
                "min": round(float(np.min(arr)), 3),
                "max": round(float(np.max(arr)), 3),
            }
    
    return stats


def main():
    parser = argparse.ArgumentParser(description="Collect realistic scene standards from Pexels")
    parser.add_argument("--api-key", required=True, help="Pexels API Key (get from https://www.pexels.com/api/)")
    parser.add_argument("--output-dir", default="./collected_images", help="Directory to store downloaded images")
    parser.add_argument("--references-dir", default="../references", help="Directory to output JSON standards file")
    parser.add_argument("--images-per-combo", type=int, default=50, help="Target images per scene combination")
    args = parser.parse_args()
    
    collect_and_analyze(args.api_key, args.output_dir, args.references_dir, args.images_per_combo)


if __name__ == "__main__":
    main()
