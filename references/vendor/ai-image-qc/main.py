#!/usr/bin/env python3
"""
AI Image Quality Check - 7-dimension parameter extraction + scene standard comparison + diagnosis

Extracts: color_temp, brightness, saturation, contrast, sky_ratio, ground_ratio, horizon_ratio
Compares against 102 scene standards from Pixar/DreamWorks animation analysis.
Auto-diagnoses failures and suggests prompt fixes.

v5 changes (based on user reviews):
- P1-1: Indoor/closeup/abstract guard for sky/ground/horizon dimensions
- P1-2: OKLCH chroma replaces HSL saturation for perceptually uniform measurement

Dependencies: numpy, Pillow, scipy (all pre-installed in Coze sandbox)
"""
import sys
import json
import os
import argparse
import numpy as np
from PIL import Image
from scipy.ndimage import uniform_filter


# ============================================================
# OKLCH color space conversion (pure numpy, no extra deps)
# Based on Björn Ottosson's Oklab spec: https://bottosson.github.io/posts/oklab/
# ============================================================
def _srgb_to_linear(c):
    """sRGB [0,255] → linear sRGB [0,1]"""
    c = c / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _linear_srgb_to_oklab(r_lin, g_lin, b_lin):
    """Linear sRGB → Oklab (vectorized for numpy arrays)"""
    # Combined M0·M1 matrix: Linear sRGB → LMS
    l = 0.4122214708 * r_lin + 0.5363325363 * g_lin + 0.0514459929 * b_lin
    m = 0.2119034982 * r_lin + 0.6806995451 * g_lin + 0.1073969566 * b_lin
    s = 0.0883024619 * r_lin + 0.2817188376 * g_lin + 0.6299787005 * b_lin
    # Cube root (nonlinear adaptation)
    l_ = np.cbrt(l)
    m_ = np.cbrt(m)
    s_ = np.cbrt(s)
    # M2: LMS' → Oklab
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return L, a, b


def compute_oklch_chroma(r_arr, g_arr, b_arr):
    """
    Compute OKLCH chroma (C) for RGB pixel arrays.
    OKLCH chroma is perceptually uniform — same C value looks equally vivid
    regardless of hue, fixing HSL's bug where blue and yellow at the same
    HSL saturation have very different perceived vividness.
    
    Returns: chroma array (float), typically 0.0~0.4 for sRGB gamut
    """
    r_lin = _srgb_to_linear(r_arr)
    g_lin = _srgb_to_linear(g_arr)
    b_lin = _srgb_to_linear(b_arr)
    L, a, b = _linear_srgb_to_oklab(r_lin, g_lin, b_lin)
    chroma = np.sqrt(a**2 + b**2)
    return chroma


def _infer_style(avg_saturation_oklch_scaled, contrast):
    """
    Infer image style: 'animation' or 'realistic'.
    Animation images typically have higher saturation (OKLCH scaled > 70) and higher contrast.
    Realistic/photo images have lower saturation and more controlled contrast.
    This is a heuristic — the user can override with --style.
    """
    if avg_saturation_oklch_scaled > 70 and contrast > 0.5:
        return "animation"
    elif avg_saturation_oklch_scaled < 55:
        return "realistic"
    else:
        return "animation"  # default to animation for backward compatibility


def _compute_color_ratio(img, n_colors=8):
    """
    Compute 60-30-10 color ratio using PIL quantize (no sklearn dependency).
    Returns top 3 color clusters with percentages and a compliance score.
    
    The 60-30-10 rule: dominant color ~60%, secondary ~30%, accent ~10%.
    Score = how close the actual distribution matches this ideal ratio.
    """
    try:
        # Quantize to n_colors using median cut (PIL built-in, no extra deps)
        small = img.resize((100, 100), Image.LANCZOS)
        quantized = small.quantize(colors=n_colors, method=0)  # 0 = median cut
        palette = quantized.getpalette()
        if palette is None:
            return {"dominant_pct": 0, "secondary_pct": 0, "accent_pct": 0, "score_60_30_10": 0}
        
        # Get histogram of quantized image
        hist = quantized.histogram()
        
        # Sort by frequency (descending)
        total = sum(hist[:n_colors])
        if total == 0:
            return {"dominant_pct": 0, "secondary_pct": 0, "accent_pct": 0, "score_60_30_10": 0}
        
        sorted_indices = sorted(range(n_colors), key=lambda i: hist[i], reverse=True)
        pcts = [hist[i] / total * 100 for i in sorted_indices]
        
        # Get RGB values for top 3
        colors = []
        for idx in sorted_indices[:3]:
            r, g, b = palette[idx*3], palette[idx*3+1], palette[idx*3+2]
            colors.append({"r": r, "g": g, "b": b, "hex": f"#{r:02x}{g:02x}{b:02x}"})
        
        dominant_pct = round(pcts[0], 1) if len(pcts) > 0 else 0
        secondary_pct = round(pcts[1], 1) if len(pcts) > 1 else 0
        accent_pct = round(pcts[2], 1) if len(pcts) > 2 else 0
        
        # Score: how close to 60-30-10 ideal (0~100)
        # Use inverse of normalized absolute deviation
        ideal = [60, 30, 10]
        actual = [dominant_pct, secondary_pct, accent_pct]
        deviation = sum(abs(a - i) for a, i in zip(actual, ideal)) / 100  # 0~1
        score = round(max(0, (1 - deviation)) * 100, 1)
        
        return {
            "dominant": colors[0] if colors else None,
            "dominant_pct": dominant_pct,
            "secondary": colors[1] if len(colors) > 1 else None,
            "secondary_pct": secondary_pct,
            "accent": colors[2] if len(colors) > 2 else None,
            "accent_pct": accent_pct,
            "score_60_30_10": score,
        }
    except Exception:
        return {"dominant_pct": 0, "secondary_pct": 0, "accent_pct": 0, "score_60_30_10": 0}


def extract_params(image_path, vertical_mode="auto"):
    """Extract 7 visual parameters + auxiliary metrics from an image."""
    try:
        img = Image.open(image_path).convert('RGB')
    except Exception as e:
        return {"error": str(e)}

    w, h = img.size
    if max(w, h) > 960:
        scale = 960 / max(w, h)
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
        w, h = img.size

    arr = np.array(img).astype(float)
    gray = 0.299 * arr[:,:,0] + 0.587 * arr[:,:,1] + 0.114 * arr[:,:,2]
    r, g, b = arr[:,:,0], arr[:,:,1], arr[:,:,2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    diff = maxc - minc

    # Saturation: OKLCH chroma (perceptually uniform, replaces HSL)
    # OKLCH chroma range: 0.0 (gray) ~ ~0.4 (vivid sRGB)
    # HSL saturation bug: same HSL sat looks very different for blue vs yellow
    # OKLCH fixes this — same C = same perceived vividness regardless of hue
    oklch_chroma = compute_oklch_chroma(r, g, b)
    avg_saturation = float(np.mean(oklch_chroma))
    # Scale to 0~255 range for backward compatibility with scene standards
    # OKLCH C ≈ 0.0~0.37 in sRGB gamut; map 0.37 → 255
    avg_saturation_scaled = round(avg_saturation / 0.37 * 255, 1)

    # Color temperature (warm pixel ratio)
    warm = np.sum((r > b) & (r > 80))
    cool = np.sum((b > r) & (b > 80))
    color_temp_ratio = warm / (warm + cool + 1)

    # Brightness
    avg_brightness = float(np.mean(gray))

    # Contrast (percentile stretch)
    p1, p99 = np.percentile(gray, [1, 99])
    contrast = float((p99 - p1) / (p99 + p1 + 1))

    # Sky ratio (top 20% of image for landscape, top 30% for portrait/9:16)
    # Auto-detect orientation for sky region
    _is_vertical = h > w * 1.2 if vertical_mode == "auto" else vertical_mode == "9:16"
    sky_region_frac = 0.30 if _is_vertical else 0.20
    top_h = max(int(h * sky_region_frac), 1)
    top = arr[:top_h]
    top_pixels = top.shape[0] * top.shape[1]
    if top_pixels == 0:
        top_pixels = 1
    sky_blue = np.sum((top[:,:,2] > 100) & (top[:,:,2] > top[:,:,0]) & (top[:,:,2] > top[:,:,1]))
    blue_ratio = float(sky_blue / top_pixels)

    # Smooth bright sky (warm sunset, overcast white sky)
    top_gray = gray[:top_h]
    filter_size = min(15, max(h // 10, 3))
    top_float = top_gray.astype(float)
    local_mean = uniform_filter(top_float, size=filter_size)
    local_var = uniform_filter((top_float - local_mean)**2, size=filter_size)
    smooth_bright = np.sum((top_gray > 130) & (local_var < 200))
    smooth_bright_ratio = float(smooth_bright / top_pixels)
    top_var = float(np.var(top_gray))
    full_var = float(np.var(gray))
    top_smoother = top_var < full_var * 0.5

    sky_ratio = blue_ratio

    # Night score
    night_score = float(np.sum(gray < 50) / gray.size)

    # Indoor score (weighted multi-signal)
    has_sky = sky_ratio > 0.1
    col_std = np.std(gray, axis=0)
    wall_cols = float(np.sum(col_std < 25)) / w
    blue_dom = float(np.sum((arr[:,:,2] > 100) & (arr[:,:,2] > arr[:,:,0]) & (arr[:,:,2] > arr[:,:,1]))) / arr.size
    green_dom = float(np.sum((arr[:,:,1] > 80) & (arr[:,:,1] > arr[:,:,0]) & (arr[:,:,1] > arr[:,:,2]))) / arr.size
    outdoor_color = blue_dom + green_dom
    warm_bright_ratio = float(np.sum((r > 200) & (g > 150) & (r > b + 50))) / arr.size
    bottom_mean = float(np.mean(gray[h//2:]))

    _indoor_score = 0.0
    if has_sky: _indoor_score -= 0.5
    if outdoor_color > 0.15: _indoor_score -= 0.3
    elif outdoor_color > 0.05: _indoor_score -= 0.1
    if wall_cols > 0.5: _indoor_score += 0.2
    elif wall_cols > 0.3: _indoor_score += 0.1
    if night_score > 0.3 and not has_sky:
        if bottom_mean < 40: _indoor_score += 0.4
        elif warm_bright_ratio > 0.01: _indoor_score -= 0.3
        else: _indoor_score += 0.2
    if not has_sky and night_score < 0.2:
        if outdoor_color < 0.05: _indoor_score += 0.3
    indoor_score = max(0.0, min(1.0, 0.5 + _indoor_score * 0.7))

    # Pass 2: apply smooth_bright sky only if NOT indoor
    dark_sky_detected = False
    if sky_ratio < 0.05 and night_score > 0.3:
        top_dark_uniform = float(np.sum((top_gray < 80) & (local_var < 100))) / top_pixels
        if top_dark_uniform > 0.5 and top_smoother:
            dark_sky_detected = True

    if sky_ratio < 0.05 and smooth_bright_ratio > 0.1 and top_smoother and indoor_score < 0.45:
        sky_ratio = smooth_bright_ratio
        has_sky = sky_ratio > 0.1
        # Recompute indoor
        _indoor_score = 0.0
        if has_sky: _indoor_score -= 0.5
        if outdoor_color > 0.15: _indoor_score -= 0.3
        elif outdoor_color > 0.05: _indoor_score -= 0.1
        if wall_cols > 0.5: _indoor_score += 0.2
        elif wall_cols > 0.3: _indoor_score += 0.1
        if night_score > 0.3 and not has_sky:
            if bottom_mean < 40: _indoor_score += 0.4
            elif warm_bright_ratio > 0.01: _indoor_score -= 0.3
            else: _indoor_score += 0.2
        if not has_sky and night_score < 0.2:
            if outdoor_color < 0.05: _indoor_score += 0.3
        indoor_score = max(0.0, min(1.0, 0.5 + _indoor_score * 0.7))

    # Ground ratio (bottom 30%)
    bottom = arr[7*h//10:]
    ground_green = np.sum(bottom[:,:,1] > bottom[:,:,0])
    ground_brown = np.sum((bottom[:,:,0] > 80) & (bottom[:,:,1] > 60) & (bottom[:,:,2] < 80))
    ground_gray = np.sum((np.abs(bottom[:,:,0] - bottom[:,:,1]) < 20) &
                         (np.abs(bottom[:,:,1] - bottom[:,:,2]) < 20) &
                         (bottom[:,:,0] > 60) & (bottom[:,:,0] < 180))
    ground_ratio = min(float((ground_green + ground_brown + ground_gray) / (bottom.shape[0] * bottom.shape[1] + 1)), 1.0)

    # Horizon position
    row_brightness = np.mean(gray, axis=1)
    bdiff = np.abs(np.diff(row_brightness))
    s, e = h // 5, 4 * h // 5
    horizon_row = s + int(np.argmax(bdiff[s:e])) if e - s > 2 else h // 2
    horizon_ratio = float(horizon_row / h)

    # Sharpness (center crop gradient)
    cx, cy = w // 2, h // 2
    cs = min(100, w // 6, h // 6)
    crop = gray[max(0, cy-cs):cy+cs, max(0, cx-cs):cx+cs]
    if crop.size > 4:
        gx = np.diff(crop, axis=1)
        gy = np.diff(crop, axis=0)
        sharpness = float(np.var(gx) + np.var(gy))
    else:
        sharpness = 0.0

    # === Dimension 8: Visual Center of Gravity ===
    # Weight each pixel by: brightness × OKLCH chroma
    # This finds where the "visually vivid content" is concentrated.
    # Compare against golden-ratio points (rule of thirds intersections)
    # to evaluate compositional quality for covers/posters.
    vividness = (gray / 255.0) * oklch_chroma  # brightness × chroma weight
    total_weight = np.sum(vividness)
    if total_weight > 0:
        y_coords = np.arange(h).reshape(-1, 1)
        x_coords = np.arange(w).reshape(1, -1)
        vcg_x = float(np.sum(vividness * x_coords) / total_weight)
        vcg_y = float(np.sum(vividness * y_coords) / total_weight)
        # Normalize to 0~1
        vcg_x_norm = vcg_x / w
        vcg_y_norm = vcg_y / h
    else:
        vcg_x_norm = 0.5
        vcg_y_norm = 0.5

    # Distance from golden-ratio point — different for portrait vs landscape
    # Landscape 16:9: standard rule of thirds (0.382, 0.382) etc.
    # Portrait 9:16: eyes at upper third → (0.382, 0.33) and (0.618, 0.33)
    if _is_vertical:
        golden_points = [(0.382, 0.33), (0.618, 0.33), (0.382, 0.618), (0.618, 0.618)]
    else:
        golden_points = [(0.382, 0.382), (0.618, 0.382), (0.382, 0.618), (0.618, 0.618)]
    vcg_golden_dist = min(
        np.sqrt((vcg_x_norm - gx)**2 + (vcg_y_norm - gy)**2)
        for gx, gy in golden_points
    )
    # Normalize: max possible distance in unit square = sqrt(2) ≈ 1.414
    vcg_golden_dist_norm = round(vcg_golden_dist / np.sqrt(2), 3)

    # === 60-30-10 Color Ratio Check ===
    # Use PIL quantize (no sklearn dependency) to cluster colors,
    # then extract top 3 color clusters and their percentages.
    color_ratio = _compute_color_ratio(img)

    return {
        "resolution": f"{w}x{h}",
        "color_temp_ratio": round(color_temp_ratio, 3),
        "avg_brightness": round(avg_brightness, 1),
        "contrast": round(contrast, 3),
        "avg_saturation": avg_saturation_scaled,
        "avg_saturation_oklch": round(avg_saturation, 4),
        "sky_ratio": round(sky_ratio, 3),
        "ground_ratio": round(ground_ratio, 3),
        "horizon_ratio": round(horizon_ratio, 3),
        "night_score": round(night_score, 3),
        "indoor_score": round(indoor_score, 3),
        "dark_sky_detected": dark_sky_detected,
        "sharpness": round(sharpness, 1),
        "vcg_x": round(vcg_x_norm, 3),
        "vcg_y": round(vcg_y_norm, 3),
        "vcg_golden_dist": vcg_golden_dist_norm,
        "color_ratio": color_ratio,
        "style_hint": _infer_style(avg_saturation_scaled, contrast),
    }


def detect_scene_type(params, standards):
    """Auto-detect the best matching scene type from 102 scene standards.
    v8: When tag match has ties, use param distance as tiebreaker.
    v8: Finer-grained saturation and brightness tags.
    """
    sky = params.get("sky_ratio", 0)
    night = params.get("night_score", 0)
    color_temp = params.get("color_temp_ratio", 0.5)
    sat = params.get("avg_saturation", 50)
    brightness = params.get("avg_brightness", 120)
    dark_sky = params.get("dark_sky_detected", False)
    indoor = params.get("indoor_score", 0.5)

    effective_sky = max(sky, 0.15) if dark_sky else sky

    tags = []

    # Light condition
    if night > 0.4: tags.append("夜")
    elif night > 0.2: tags.append("暮")
    elif color_temp > 0.75 and sat > 70: tags.append("暖")
    elif color_temp < 0.4: tags.append("冷")
    else: tags.append("暖")  # default to warm for neutral

    # Saturation level - v8: three tiers instead of two
    if sat > 120: tags.append("高饱")
    elif sat > 55: tags.append("中饱")
    else: tags.append("低饱")

    # Contrast level
    con = params.get("contrast", 0.5)
    if con > 0.6: tags.append("高对")
    else: tags.append("低对")

    # Sky presence
    if effective_sky > 0.05: tags.append("有天")
    else: tags.append("无天")

    # Indoor/outdoor
    if indoor > 0.55 and effective_sky < 0.02: tags.append("内")
    else: tags.append("外")

    # v8: Brightness tier for finer discrimination
    if brightness < 50: tags.append("极暗")
    elif brightness < 100: tags.append("暗")
    elif brightness < 150: tags.append("中亮")
    else: tags.append("亮")

    # Find all candidates with best tag score
    best_score = 0
    candidates = []
    scene_stds = standards.get("scene_standards", {})

    for std_name, std_data in scene_stds.items():
        if "categories" not in std_data:
            continue
        required = std_data["categories"]
        matched = sum(1 for c in required if c in tags)
        score = matched / len(required) if required else 0
        if score > best_score:
            best_score = score
            candidates = [(std_name, std_data)]
        elif score == best_score:
            candidates.append((std_name, std_data))

    # v8: When multiple candidates tie on tag score, use param distance as tiebreaker
    if len(candidates) > 1 and best_score > 0:
        best_match = None
        best_dist = float('inf')
        for std_name, std_data in candidates:
            std_params = std_data.get("params", {})
            total_dist = 0
            count = 0
            for key in ["color_temp_ratio", "avg_brightness", "avg_saturation", "sky_ratio"]:
                if key in std_params and key in params:
                    std_mean = std_params[key].get("median", std_params[key].get("mean", 0))
                    std_range = std_params[key].get("max", 1) - std_params[key].get("min", 0) + 0.01
                    dist = abs(params[key] - std_mean) / std_range
                    total_dist += dist
                    count += 1
            if count > 0:
                avg_dist = total_dist / count
                if avg_dist < best_dist:
                    best_dist = avg_dist
                    best_match = std_name
        if best_match is None:
            best_match = candidates[0][0]
    elif len(candidates) >= 1:
        best_match = candidates[0][0]
    else:
        best_match = None

    return best_match, best_score, tags


def check_against_standard(params, std_name, std_data):
    """Check image params against a specific scene standard. Returns pass/warn/fail per dimension."""
    results = {"standard": std_name, "checks": [], "pass": 0, "warn": 0, "fail": 0, "diagnoses": [],
               "skipped_dims": []}
    std_params = std_data.get("params", {})

    # P1-1: Guard for sky/ground/horizon dimensions in indoor/closeup/abstract scenes
    # When indoor_score > 0.6 and sky_ratio < 0.02, these 3 dims are unreliable
    # because there's no sky/ground/horizon to detect.
    indoor = params.get("indoor_score", 0)
    sky = params.get("sky_ratio", 0)
    night = params.get("night_score", 0)
    skip_outdoor_dims = False
    skip_reason = ""
    
    if indoor > 0.6 and sky < 0.02:
        skip_outdoor_dims = True
        skip_reason = "室内场景（indoor_score={:.2f}, sky_ratio={:.3f}）".format(indoor, sky)
    elif sky < 0.01 and night < 0.2 and indoor > 0.4:
        skip_outdoor_dims = True
        skip_reason = "疑似室内/特写（sky_ratio={:.3f}, indoor_score={:.2f}）".format(sky, indoor)

    check_keys = [
        ("color_temp_ratio", "color_temp_ratio", "色温"),
        ("avg_brightness", "avg_brightness", "亮度"),
        ("avg_saturation", "avg_saturation", "饱和度"),
        ("contrast", "contrast", "对比度"),
        ("sky_ratio", "sky_ratio", "天空占比"),
        ("ground_ratio", "ground_ratio", "地面占比"),
        ("horizon_ratio", "horizon_ratio", "地平线位置"),
    ]

    for img_key, std_key, label in check_keys:
        if std_key not in std_params or img_key not in params:
            continue

        # P1-1: Skip sky/ground/horizon for indoor/closeup/abstract
        if skip_outdoor_dims and img_key in ("sky_ratio", "ground_ratio", "horizon_ratio"):
            val = params[img_key]
            results["skipped_dims"].append({
                "param": label, "value": f"{val:.4f}", "reason": skip_reason
            })
            results["checks"].append({
                "param": label, "value": f"{val:.4f}",
                "range": "N/A", "status": "⏭️", "pass": True,
                "skip_reason": skip_reason
            })
            results["pass"] += 1
            continue

        val = params[img_key]
        std = std_params[std_key]
        std_min = std.get("min", std.get("p25", None))
        std_max = std.get("max", std.get("p75", None))
        std_mean = std.get("mean", std.get("median", None))

        if std_min is None and std_mean is not None:
            std_min = std_mean * 0.7
            std_max = std_mean * 1.3
        elif std_min is None:
            std_min = 0
        if std_max is None and std_mean is not None:
            std_max = std_mean * 1.3
        elif std_max is None:
            std_max = 1

        # Micro sky tolerance: 0.0 ≈ 0.002 when median < 0.05
        if img_key == "sky_ratio" and std_mean is not None and std_mean < 0.05:
            if val < 0.02 and std_min < 0.05:
                results["pass"] += 1
                results["checks"].append({"param": label, "value": f"{val:.4f}", "range": f"{std_min:.4f}~{std_max:.4f}", "status": "✅", "pass": True})
                continue

        range_span = std_max - std_min
        tolerance = range_span * 0.2

        diagnosis = None
        if std_min - tolerance <= val <= std_max + tolerance:
            status = "✅"
            results["pass"] += 1
        elif std_min - tolerance * 2 <= val <= std_max + tolerance * 2:
            status = "⚠️"
            results["warn"] += 1
            diagnosis = f"{label}偏高(val={val:.3f}, range={std_min:.3f}~{std_max:.3f})" if val > std_max else f"{label}偏低(val={val:.3f}, range={std_min:.3f}~{std_max:.3f})"
        else:
            status = "❌"
            results["fail"] += 1
            diagnosis = f"{label}偏高(val={val:.3f}, range={std_min:.3f}~{std_max:.3f})" if val > std_max else f"{label}偏低(val={val:.3f}, range={std_min:.3f}~{std_max:.3f})"

        check = {"param": label, "value": f"{val:.3f}", "range": f"{std_min:.3f}~{std_max:.3f}", "status": status}
        if diagnosis:
            check["diagnosis_hint"] = diagnosis
            results["diagnoses"].append({"key": img_key, "hint": diagnosis, "status": status})
        results["checks"].append(check)

    return results


def check_scene_elements(params, elements_config):
    """Check scene elements using param_rule detection (pure parameter thresholds)."""
    results = {"required": [], "excluded": [], "summary": {"found": 0, "missing": 0, "extra": 0}}

    for elem in elements_config.get("required_elements", []):
        detection = elem.get("detection", "unknown")
        elem_name = elem.get("name", "?")

        if detection != "param_rule":
            results["required"].append({"name": elem_name, "status": "🔍", "note": f"非参数检测({detection})，跳过"})
            continue

        param_name = elem.get("param")
        min_val = elem.get("min")
        max_val = elem.get("max")

        if not param_name or param_name not in params:
            results["required"].append({"name": elem_name, "status": "⚠️", "note": f"参数{param_name}不存在"})
            continue

        actual = params[param_name]
        in_range = True
        if min_val is not None and actual < min_val:
            in_range = False
        if max_val is not None and actual > max_val:
            in_range = False

        if in_range:
            results["required"].append({"name": elem_name, "status": "✅", "value": f"{actual:.3f}", "range": f"[{min_val}, {max_val}]"})
            results["summary"]["found"] += 1
        else:
            results["required"].append({"name": elem_name, "status": "❌", "value": f"{actual:.3f}", "range": f"[{min_val}, {max_val}]", "note": f"超出范围"})
            results["summary"]["missing"] += 1

    for elem in elements_config.get("excluded_elements", []):
        detection = elem.get("detection", "unknown")
        elem_name = elem.get("name", "?")

        if detection != "param_rule":
            results["excluded"].append({"name": elem_name, "status": "🔍", "note": "非参数检测，跳过"})
            continue

        param_name = elem.get("param")
        min_val = elem.get("min")
        max_val = elem.get("max")

        if not param_name or param_name not in params:
            results["excluded"].append({"name": elem_name, "status": "⚠️", "note": f"参数{param_name}不存在"})
            continue

        actual = params[param_name]
        in_range = True
        if min_val is not None and actual < min_val:
            in_range = False
        if max_val is not None and actual > max_val:
            in_range = False

        if in_range:
            results["excluded"].append({"name": elem_name, "status": "❌", "value": f"{actual:.3f}", "range": f"[{min_val}, {max_val}]", "note": "排除元素条件满足，可能存在"})
            results["summary"]["extra"] += 1
        else:
            results["excluded"].append({"name": elem_name, "status": "✅", "value": f"{actual:.3f}", "range": f"[{min_val}, {max_val}]", "note": "排除元素条件不满足"})

    return results


def lookup_prompt_mapping(params, prompt_map, platform="generic"):
    """Look up parameter→prompt language suggestions.
    platform: 'generic' (default, no locale output), 'jimeng' (即梦中文), 
              'midjourney', 'sd' etc. Extensible via prompt_locale field.
    """
    suggestions = []
    for param_key, ranges in prompt_map.items():
        if param_key == "_meta" or param_key not in params:
            continue
        val = params[param_key]
        for r in ranges.get("ranges", []):
            if r["min"] <= val <= r["max"]:
                entry = {"param": param_key, "value": val, "label": r["label"], "prompt_zh": r["prompt_zh"], "note": r.get("note", "")}
                # v8.1: locale-specific prompts via --platform
                # New format: prompt_locale.zh-CN.jimeng / prompt_locale.zh-CN.sd etc.
                # Legacy format: prompt_zh_native (treated as jimeng)
                if platform != "generic":
                    locale_data = r.get("prompt_locale", {})
                    # Try new format first: prompt_locale.{locale}.{platform}
                    locale_found = False
                    for locale_key, platform_map in locale_data.items():
                        if platform in platform_map:
                            entry["prompt_locale"] = {"locale": locale_key, "platform": platform, "text": platform_map[platform]}
                            locale_found = True
                            break
                    # Fallback: legacy prompt_zh_native (treated as jimeng)
                    if not locale_found and platform == "jimeng" and "prompt_zh_native" in r:
                        entry["prompt_locale"] = {"locale": "zh-CN", "platform": "jimeng", "text": r["prompt_zh_native"]}
                suggestions.append(entry)
                break
    return suggestions


def diagnose_failures(check_results, elements_results, diagnosis_map):
    """Auto-diagnose failures and suggest prompt fixes."""
    fixes = []
    param_diagnosis_map = {
        "color_temp_ratio": {"high": "D01", "low": "D02"},
        "avg_saturation": {"high": "D03", "low": "D04"},
        "avg_brightness": {"high": "D05", "low": "D06"},
        "sky_ratio": {"high": "D08", "low": "D07"},
        "contrast": {"high": "D14", "low": "D14"},
    }

    for diag in check_results.get("diagnoses", []):
        key = diag["key"]
        hint = diag["hint"]
        if key in param_diagnosis_map:
            is_high = "偏高" in hint or "超出" in hint
            is_low = "偏低" in hint
            diag_id = param_diagnosis_map[key].get("high" if is_high else "low")
            if diag_id:
                for d in diagnosis_map.get("diagnoses", []):
                    if d["id"] == diag_id:
                        fixes.append({"diagnosis_id": d["id"], "name": d["name"], "severity": d["severity"],
                                      "action": d["action"], "param_hint": hint})
                        break

    if elements_results:
        for elem in elements_results.get("required", []):
            if elem["status"] == "❌":
                fixes.append({"diagnosis_id": "D10", "name": f"场景元素缺失: {elem['name']}", "severity": "high",
                              "action": {"prompt_add": f"(({elem['name']}))", "note": "用双括号强化缺失元素"},
                              "param_hint": elem.get('note', '未检测到')})
        for elem in elements_results.get("excluded", []):
            if elem["status"] == "❌":
                fixes.append({"diagnosis_id": "D11", "name": f"排除元素出现: {elem['name']}", "severity": "high",
                              "action": {"prompt_add": f"[no {elem['name']}]", "note": "用方括号强化排除"},
                              "param_hint": elem.get('note', '')})

    return fixes


def find_top_matches(params, standards, top_n=3):
    """Find top N best matching scene standards by param distance."""
    scores = []
    scene_stds = standards.get("scene_standards", {})
    for std_name, std_data in scene_stds.items():
        std_params = std_data.get("params", {})
        total_dist = 0
        count = 0
        for key in ["color_temp_ratio", "avg_brightness", "avg_saturation", "sky_ratio", "horizon_ratio"]:
            if key in std_params and key in params:
                std_mean = std_params[key].get("median", std_params[key].get("mean", 0))
                std_range = std_params[key].get("max", 1) - std_params[key].get("min", 0) + 0.01
                dist = abs(params[key] - std_mean) / std_range
                total_dist += dist
                count += 1
        if count > 0:
            scores.append((std_name, total_dist / count, std_data.get("frame_count", 0), std_data.get("name_zh", "")))
    scores.sort(key=lambda x: x[1])
    return scores[:top_n]


def run_check(image_path, references_dir, scene_override=None, show_detail=False, do_diagnose=True, do_prompt_map=True, style="auto", vertical="auto", platform="generic"):
    """Main check function - returns structured results dict."""
    # Load reference data
    standards_path = os.path.join(references_dir, "scene_standards.json")
    elements_path = os.path.join(references_dir, "scene_elements.json")
    diagnosis_path = os.path.join(references_dir, "diagnosis_fix_map.json")
    prompt_map_path = os.path.join(references_dir, "param_to_prompt_map.json")

    with open(standards_path) as f:
        standards = json.load(f)

    # Load style-specific standards if available
    realistic_standards = None
    realistic_standards_path = os.path.join(references_dir, "scene_standards_realistic.json")
    if os.path.exists(realistic_standards_path):
        with open(realistic_standards_path) as f:
            realistic_standards = json.load(f)

    elements_data = None
    if os.path.exists(elements_path):
        with open(elements_path) as f:
            elements_data = json.load(f)

    diagnosis_map = None
    if os.path.exists(diagnosis_path):
        with open(diagnosis_path) as f:
            diagnosis_map = json.load(f)

    prompt_map = None
    if os.path.exists(prompt_map_path):
        with open(prompt_map_path) as f:
            prompt_map = json.load(f)

    # Step 1: Extract params (with vertical-aware sky detection)
    params = extract_params(image_path, vertical_mode=vertical)
    if "error" in params:
        return {"error": params["error"]}

    # Step 2: Determine effective style with override tracking
    auto_inferred_style = params.get("style_hint", "animation")
    if style == "auto":
        effective_style = auto_inferred_style
        user_override = None
    else:
        effective_style = style  # Always respect user's explicit choice
        user_override = style

    # Select standards based on style (fallback to animation if realistic not available)
    standards_used = "animation"
    fallback_reason = None
    if effective_style == "realistic" and realistic_standards is not None:
        active_standards = realistic_standards
        standards_used = "realistic"
    elif effective_style == "realistic" and realistic_standards is None:
        # Fallback: realistic requested but file not available
        active_standards = standards
        fallback_reason = "scene_standards_realistic.json not found"
    else:
        active_standards = standards

    # Build style_info for transparency
    style_info = {
        "user_override": user_override,
        "auto_inferred": auto_inferred_style,
        "effective": effective_style,
        "standards_used": standards_used,
    }
    if fallback_reason:
        style_info["fallback_reason"] = fallback_reason

    # Step 3: Detect scene type
    detected_scene, confidence, tags = detect_scene_type(params, active_standards)
    scene_name = scene_override or detected_scene

    # Step 4: Check against standard
    scene_stds = active_standards.get("scene_standards", {})
    check_result = None
    if scene_name in scene_stds:
        std_data = scene_stds[scene_name]
        check_result = check_against_standard(params, scene_name, std_data)

    # Step 5: Check scene elements
    elements_result = None
    if elements_data and scene_name in elements_data:
        elements_result = check_scene_elements(params, elements_data[scene_name])

    # Step 6: Top matches
    top_matches = find_top_matches(params, active_standards)

    # Step 7: Prompt mapping
    prompt_suggestions = None
    if do_prompt_map and prompt_map:
        prompt_suggestions = lookup_prompt_mapping(params, prompt_map, platform=platform)

    # Step 8: Diagnosis
    diagnosis_fixes = None
    if do_diagnose and diagnosis_map and check_result:
        diagnosis_fixes = diagnose_failures(check_result, elements_result, diagnosis_map)

    # Determine orientation from image resolution
    w, h = 0, 0
    if "resolution" in params:
        parts = params["resolution"].split("x")
        if len(parts) == 2:
            w, h = int(parts[0]), int(parts[1])
    if vertical == "auto":
        orientation = "9:16" if h > w * 1.2 else ("16:9" if w > h * 1.2 else "1:1")
    else:
        orientation = vertical

    return {
        "image": image_path,
        "params": params,
        "effective_style": effective_style,
        "style_info": style_info,
        "orientation": orientation,
        "detected_scene": scene_name,
        "scene_confidence": round(confidence, 3),
        "scene_tags": tags,
        "scene_description": scene_stds.get(scene_name, {}).get("name_zh", ""),
        "check_result": check_result,
        "elements_result": elements_result,
        "top_matches": [{"id": m[0], "distance": round(m[1], 3), "frames": m[2], "name_zh": m[3]} for m in top_matches],
        "prompt_suggestions": prompt_suggestions,
        "diagnosis_fixes": diagnosis_fixes,
        "platform": platform,
    }


def main():
    parser = argparse.ArgumentParser(description="AI Image Quality Check - 7-dimension analysis + scene standard comparison")
    parser.add_argument("image", help="Path to the image file, or directory for batch mode")
    parser.add_argument("--references", default=None, help="Path to references directory (default: same dir as script)")
    parser.add_argument("--scene", default=None, help="Override scene type (e.g. SS-001)")
    parser.add_argument("--detail", action="store_true", help="Show detailed output")
    parser.add_argument("--no-diagnose", action="store_true", help="Skip diagnosis")
    parser.add_argument("--no-prompt-map", action="store_true", help="Skip prompt mapping")
    parser.add_argument("--batch", action="store_true", help="Batch mode: process all images in directory")
    parser.add_argument("--style", choices=["auto", "animation", "realistic"], default="auto", help="Image style for standard matching (default: auto-detect)")
    parser.add_argument("--vertical", choices=["auto", "9:16", "16:9", "1:1"], default="auto", help="Orientation mode for composition/sky standards (default: auto-detect from resolution)")
    parser.add_argument("--platform", choices=["generic", "jimeng", "midjourney", "sd"], default="generic", help="Prompt locale platform: generic=no locale output, jimeng=即梦中文, midjourney=Midjourney, sd=Stable Diffusion (default: generic)")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    references_dir = args.references or os.path.join(os.path.dirname(os.path.abspath(__file__)), "references")

    # Determine image paths
    image_paths = []
    if args.batch and os.path.isdir(args.image):
        exts = ('.jpg', '.jpeg', '.png', '.webp', '.bmp')
        for f in sorted(os.listdir(args.image)):
            if f.lower().endswith(exts):
                image_paths.append(os.path.join(args.image, f))
        if not image_paths:
            print(f"No image files found in {args.image}")
            sys.exit(1)
    else:
        image_paths = [args.image]

    # Process images
    results = []
    for img_path in image_paths:
        result = run_check(img_path, references_dir, scene_override=args.scene,
                           show_detail=args.detail, do_diagnose=not args.no_diagnose,
                           do_prompt_map=not args.no_prompt_map, style=args.style,
                           vertical=args.vertical, platform=args.platform)
        results.append(result)

    # Batch JSON output
    if args.batch and args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return

    # Single image JSON output
    if not args.batch and args.json:
        print(json.dumps(results[0], ensure_ascii=False, indent=2))
        return

    # Human-readable output for each image
    for result in results:
        if "error" in result:
            print(f"ERROR: {result['error']}")
            continue

        print(f"📷 Image: {result['image']}")
        print(f"📐 Resolution: {result['params']['resolution']}")
        style_str = result.get('effective_style', 'animation')
        style_tag = "🎬" if style_str == "animation" else "📷"
        print(f"{style_tag} Style: {style_str}")
        # v8: Show style override info
        si = result.get('style_info', {})
        if si.get('user_override') and si.get('user_override') != si.get('auto_inferred'):
            fb = f" (⚠️ fallback: {si.get('standards_used')} standards, {si.get('fallback_reason', 'N/A')})" if si.get('fallback_reason') else ""
            print(f"   user_override={si['user_override']}, auto_inferred={si['auto_inferred']}, using: {si['effective']}{fb}")
        # v8: Show orientation
        orient = result.get('orientation', '1:1')
        orient_tag = "📱" if orient == "9:16" else ("🖥️" if orient == "16:9" else "⬜")
        print(f"{orient_tag} Orientation: {orient}")
        print()
        print(f"🎬 Detected Scene: {result['detected_scene']} ({result['scene_description']})")
        print(f"   Tags: {result['scene_tags']}, Confidence: {result['scene_confidence']:.0%}")
        print()

        # 7-dimension check
        if result['check_result']:
            cr = result['check_result']
            print(f"=== 7维参数检测 ({cr['standard']}) ===")
            for check in cr['checks']:
                diag = f" ← {check['diagnosis_hint']}" if 'diagnosis_hint' in check else ""
                skip = f" ⏭️ {check.get('skip_reason', '')}" if 'skip_reason' in check else ""
                print(f"  {check['status']} {check['param']}: {check['value']} (标准: {check['range']}){diag}{skip}")
            print(f"\n  结果: ✅{cr['pass']} ⚠️{cr['warn']} ❌{cr['fail']}")
            if cr.get('skipped_dims'):
                print(f"  ⏭️ 跳过维度: {', '.join(d['param'] for d in cr['skipped_dims'])}（{cr['skipped_dims'][0]['reason']}）")
            if cr['fail'] == 0 and cr['warn'] <= 2:
                print("  ✅ 通过")
            elif cr['fail'] == 0:
                print("  ⚠️ 基本通过（有轻微偏差）")
            else:
                print("  ❌ 未通过（需要调整）")
        else:
            print(f"⚠️ 场景 {result['detected_scene']} 未在标准库中找到")
            print("原始参数:")
            for k, v in result['params'].items():
                print(f"  {k}: {v}")

        # Visual Center of Gravity
        params = result['params']
        vcg_x = params.get('vcg_x', 0.5)
        vcg_y = params.get('vcg_y', 0.5)
        vcg_dist = params.get('vcg_golden_dist', 0)
        print(f"\n=== 视觉重心位置（第8维）===")
        print(f"  重心坐标: ({vcg_x:.1%}, {vcg_y:.1%})")
        if vcg_dist <= 0.15:
            vcg_status = "✅"
        elif vcg_dist <= 0.3:
            vcg_status = "⚠️"
        else:
            vcg_status = "❌"
        print(f"  与黄金分割点距离: {vcg_dist:.3f} {vcg_status} (≤0.15=优秀, ≤0.3=可接受)")

        # 60-30-10 Color Ratio
        cr_data = params.get('color_ratio', {})
        if cr_data.get('dominant_pct', 0) > 0:
            print(f"\n=== 60-30-10 配色比例校验 ===")
            dom = cr_data.get('dominant', {})
            sec = cr_data.get('secondary', {})
            acc = cr_data.get('accent', {})
            print(f"  主色: {dom.get('hex', '?')} ({cr_data['dominant_pct']}%)  目标60%")
            print(f"  辅色: {sec.get('hex', '?')} ({cr_data['secondary_pct']}%)  目标30%")
            print(f"  点缀色: {acc.get('hex', '?')} ({cr_data['accent_pct']}%)  目标10%")
            score = cr_data.get('score_60_30_10', 0)
            if score >= 70:
                ratio_status = "✅"
            elif score >= 40:
                ratio_status = "⚠️"
            else:
                ratio_status = "❌"
            print(f"  60-30-10符合度: {score}{ratio_status} (≥70=优秀, ≥40=可接受)")

        # Elements check
        if result['elements_result']:
            er = result['elements_result']
            print(f"\n=== 场景元素检测 ===")
            for elem in er['required']:
                extra = f" ({elem.get('note', '')})" if elem.get('note') else ""
                print(f"  {elem['status']} {elem['name']}: {elem.get('value', '')} in {elem.get('range', '')}{extra}")
            for elem in er['excluded']:
                extra = f" ({elem.get('note', '')})" if elem.get('note') else ""
                print(f"  {elem['status']} {elem['name']}: {elem.get('value', '')} in {elem.get('range', '')}{extra}")
            s = er['summary']
            print(f"  摘要: 检出={s['found']} 缺失={s['missing']} 违禁={s['extra']}")

        # Top matches
        if result['top_matches']:
            print(f"\n=== 最接近的场景标准 Top 3 ===")
            for m in result['top_matches']:
                print(f"  {m['id']} ({m['name_zh']}): 距离={m['distance']:.3f}")

        # Prompt suggestions
        if result['prompt_suggestions']:
            print(f"\n=== 提示词建议 ===")
            for s in result['prompt_suggestions']:
                note = f" ({s['note']})" if s.get('note') else ""
                locale_str = ""
                if s.get('prompt_locale'):
                    pl = s['prompt_locale']
                    locale_str = f"\n     🌐 [{pl['locale']}/{pl['platform']}] {pl['text']}"
                print(f"  {s['param']}: {s['value']} → [{s['label']}] {s['prompt_zh']}{note}{locale_str}")

        # Diagnosis
        if result['diagnosis_fixes']:
            print(f"\n=== 诊断修复建议 ===")
            for fix in result['diagnosis_fixes']:
                print(f"\n  🔧 [{fix['diagnosis_id']}] {fix['name']} (严重度: {fix['severity']})")
                action = fix.get('action', {})
                if 'prompt_add' in action:
                    print(f"     → 提示词增加: {action['prompt_add']}")
                if 'prompt_remove' in action:
                    print(f"     → 提示词移除: {action['prompt_remove']}")
                if 'note' in action:
                    print(f"     📝 {action['note']}")
                print(f"     原因: {fix['param_hint']}")

        # Separator between batch images
        if len(results) > 1:
            print("\n" + "="*60)

    # Batch summary
    if len(results) > 1:
        total = len(results)
        passed = sum(1 for r in results if 'check_result' in r and r['check_result'] and r['check_result']['fail'] == 0)
        print(f"\n📊 批量检测汇总: {total}张图片, {passed}张通过, {total - passed}张未通过")


if __name__ == "__main__":
    main()
