#!/usr/bin/env python3
"""
Generate scene_standards_realistic.json from a local directory of realistic/photo images.
Use this if you don't have a Pexels API key — just organize your CC0/public domain photos
into subdirectories by scene type.

Usage:
    python3 generate_realistic_from_local.py --images-dir /path/to/photos --references-dir ../references

Directory structure expected:
    /path/to/photos/
    ├── night-warm-vibrant-outdoor/   (any images that fit this scene type)
    │   ├── img001.jpg
    │   ├── img002.png
    │   └── ...
    ├── day-cool-muted-sky/
    │   └── ...
    └── ...

The script will:
1. Scan each subdirectory for images
2. Run extract_params() on each image
3. Auto-classify by 6-axis tags
4. Compute median/min/max statistics
5. Generate scene_standards_realistic.json
"""

import argparse
import json
import os
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from main import extract_params, detect_scene_type


def generate_from_local(images_dir, references_dir, min_images_per_scene=10):
    """Generate realistic standards from local images."""
    # Load animation standards as reference for classification
    standards_path = os.path.join(references_dir, "scene_standards.json")
    with open(standards_path) as f:
        animation_standards = json.load(f)
    
    # Collect params grouped by auto-detected scene type
    scene_params = {}  # scene_name -> list of params
    total_images = 0
    total_errors = 0
    
    # Walk through images_dir
    for root, dirs, files in os.walk(images_dir):
        exts = ('.jpg', '.jpeg', '.png', '.webp', '.bmp')
        image_files = [f for f in files if f.lower().endswith(exts)]
        
        if not image_files:
            continue
        
        subdir_name = os.path.basename(root) or os.path.basename(images_dir)
        print(f"Processing: {subdir_name} ({len(image_files)} images)")
        
        for f in image_files:
            img_path = os.path.join(root, f)
            try:
                params = extract_params(img_path)
                if "error" in params:
                    total_errors += 1
                    continue
                
                # Auto-detect scene type using animation standards as classification reference
                detected_scene, confidence, tags = detect_scene_type(params, animation_standards)
                
                if detected_scene not in scene_params:
                    scene_params[detected_scene] = []
                scene_params[detected_scene].append(params)
                total_images += 1
            except Exception as e:
                total_errors += 1
                continue
    
    print(f"\nProcessed: {total_images} images, {total_errors} errors")
    
    # Also accept flat directory of images (auto-classify each)
    if total_images == 0 and os.path.isdir(images_dir):
        exts = ('.jpg', '.jpeg', '.png', '.webp', '.bmp')
        files = [f for f in os.listdir(images_dir) if f.lower().endswith(exts)]
        print(f"Trying flat directory: {len(files)} images")
        for f in files:
            img_path = os.path.join(images_dir, f)
            try:
                params = extract_params(img_path)
                if "error" in params:
                    continue
                detected_scene, confidence, tags = detect_scene_type(params, animation_standards)
                if detected_scene not in scene_params:
                    scene_params[detected_scene] = []
                scene_params[detected_scene].append(params)
                total_images += 1
            except Exception:
                continue
        print(f"After flat scan: {total_images} images")
    
    # Generate standards from collected params
    all_results = {}
    for scene_name, params_list in sorted(scene_params.items()):
        if len(params_list) < min_images_per_scene:
            print(f"  ⚠️ {scene_name}: only {len(params_list)} images (min={min_images_per_scene}), skipping")
            continue
        
        # Get scene metadata from animation standards
        anim_data = animation_standards.get("scene_standards", {}).get(scene_name, {})
        
        stats = _compute_stats(params_list)
        all_results[f"RS-{scene_name[3:]}"] = {  # Convert SS-076 → RS-076
            "name_zh": anim_data.get("name_zh", scene_name),
            "combo_key": anim_data.get("combo_key", ""),
            "categories": anim_data.get("categories", []),
            "frame_count": len(params_list),
            "style": "realistic",
            "params": stats,
        }
        print(f"  ✅ {scene_name} → RS-{scene_name[3:]}: {len(params_list)} images")
    
    # Write output
    output = {"scene_standards": all_results}
    output_path = os.path.join(references_dir, "scene_standards_realistic.json")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    
    print(f"\n✅ Generated {output_path}")
    print(f"   Scene types: {len(all_results)}")
    print(f"   Total images: {sum(v['frame_count'] for v in all_results.values())}")
    
    return output_path


def _compute_stats(params_list):
    """Compute median/min/max for each parameter."""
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
    parser = argparse.ArgumentParser(description="Generate realistic scene standards from local images")
    parser.add_argument("--images-dir", required=True, help="Directory containing realistic/photo images")
    parser.add_argument("--references-dir", default="../references", help="Output directory for standards JSON")
    parser.add_argument("--min-images", type=int, default=10, help="Minimum images per scene type")
    args = parser.parse_args()
    
    generate_from_local(args.images_dir, args.references_dir, args.min_images)


if __name__ == "__main__":
    main()
