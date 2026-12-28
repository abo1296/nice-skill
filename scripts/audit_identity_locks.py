# -*- coding: utf-8 -*-
"""角色一致性审计（硬闸门）：先查提示词有没有把人写住，再（可选）查分镜图有没有漂。

提示词层（总是执行）：
  1. 每镜出场的角色，必须带 @[角色名] 参考锚
  2. 每镜出场的角色，必须至少命中一个「服装/配饰」锁面（从 project.json 描述里抽）
  3. 不在本镜 characters_in_scene 里的角色，不应被 @[] 绑定

图像层（给 --storyboards-dir + --sheets-dir 才执行，需 numpy/opencv）：
  4. 应有人物的镜头，画面几乎没有肤色像素 → WARN（人物可能没入画）
  5. 同一场景的分镜中心区色相/饱和度直方图与场景资产图偏差过大 → WARN（光色漂移）

⚠️ 图像层不是人脸识别：它抓的是「人物在不在画面里」和「光色漂不漂」，
   不做身份判定；身份由提示词层的参考锚 + 服装锁面负责。

用法：
  python audit_identity_locks.py --project-json project.json \
      --script-plan build/script_plan.json --prompts build/prompts.json \
      [--storyboards-dir storyboards --sheets-dir .] [--json]
退出码：有 FAIL → 1；只有 WARN → 0。
"""
from __future__ import annotations

import argparse
import json
import os
import re

ANCHOR_RE = re.compile(r"@\[([^\]]+)\]")
WARDROBE_RE = re.compile(
    r"(深灰|浅灰|白色|黑色|粉色|浅蓝|深蓝|红色|米色|棕色|藏青|酒红)"
    r"[^，。；、\n]{0,6}?(连帽卫衣|卫衣|衬衫|风衣|西装|直筒裤|牛仔裤|运动裤|球鞋|皮鞋|腕表|针织开衫|内搭)")
TEXT_FIELDS = ("scene", "composition", "first_frame", "scene_anchor", "subject")


def _text_of(prompt) -> str:
    parts = []
    img = prompt.get("image_prompt") or {}
    for k in TEXT_FIELDS:
        v = img.get(k)
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, dict):
            parts.extend(str(x) for x in v.values())
    vid = prompt.get("video_prompt") or {}
    parts.extend(str(v) for v in vid.values())
    return "\n".join(parts)


def wardrobe_of(desc: str):
    return sorted(set("%s%s" % (m.group(1), m.group(2)) for m in WARDROBE_RE.finditer(desc or "")))


CLOSE_TYPES = {"Close-up", "Extreme Close-up", "Close Up", "Extreme Close Up"}


def image_checks(args, plan, prompts, fails, warns):
    """图像层：人物存在性（肤色像素）+ 场景光色漂移（中心区直方图）。"""
    try:
        import cv2
        import numpy as np
    except Exception as exc:  # noqa: BLE001
        warns.append("图像层跳过：numpy/opencv 不可用（%s）" % exc)
        return

    def load_bgr(path):
        # OpenCV 5 在 Windows 上读不了中文路径，先按字节读再解码
        try:
            buf = np.fromfile(path, dtype=np.uint8)
            return cv2.imdecode(buf, cv2.IMREAD_COLOR)
        except Exception:  # noqa: BLE001
            return None

    def center_hsv(img):
        h, w = img.shape[:2]
        crop = img[int(h * 0.2):int(h * 0.9), int(w * 0.15):int(w * 0.85)]
        return cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)

    def scene_hsv(img):
        """顶部 25% + 底部 15%：尽量避开人物，取环境光色。"""
        h, w = img.shape[:2]
        top = img[:int(h * 0.25), :]
        bottom = img[int(h * 0.85):, :]
        band = np.concatenate([top, bottom], axis=0)
        return cv2.cvtColor(band, cv2.COLOR_BGR2HSV)

    def hist_of(hsv):
        hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
        return hist

    def skin_ratio(hsv):
        # 宽松肤色范围；用于判断「画面里有没有人」，不做身份判定
        h, s, v = cv2.split(hsv)
        mask1 = (h >= 0) & (h <= 25) & (s >= 30) & (s <= 200) & (v >= 60)
        mask2 = (h >= 160) & (h <= 180) & (s >= 30) & (s <= 200) & (v >= 60)
        return float(np.count_nonzero(mask1 | mask2)) / float(h.size)

    sheet_hist = {}
    # 场景资产图作为光色基准
    for s in plan.get("scenes") or []:
        locs = s.get("scenes") or []
        if not locs:
            continue
        p = os.path.join(args.sheets_dir, "scenes", locs[0] + ".png")
        if os.path.exists(p):
            img = load_bgr(p)
            if img is not None:
                sheet_hist[locs[0]] = hist_of(scene_hsv(img))

    checked = 0
    for s in plan.get("scenes") or []:
        sid = s.get("scene_id")
        p = os.path.join(args.storyboards_dir, "scene_%s.png" % sid)
        if not os.path.exists(p):
            continue
        img = load_bgr(p)
        if img is None:
            continue
        checked += 1
        expected = s.get("characters_in_scene") or []
        if expected:
            ratio = skin_ratio(center_hsv(img))
            if ratio < 0.005:
                warns.append("%s 应有人物，但肤色像素只有 %.2f%%，确认人物是否入画/是否过曝"
                             % (sid, ratio * 100))
        locs = s.get("scenes") or []
        try:
            shot_type = ((prompts.get(sid) or {}).get("image_prompt") or {}).get(
                "composition", {}).get("shot_type")
        except Exception:  # noqa: BLE001
            shot_type = None
        if locs and locs[0] in sheet_hist and shot_type not in CLOSE_TYPES:
            dist = float(cv2.compareHist(hist_of(scene_hsv(img)), sheet_hist[locs[0]],
                                         cv2.HISTCMP_BHATTACHARYYA))
            if dist > 0.75:
                warns.append("%s 与场景资产图的光色偏差 %.2f，检查是否换光/换景"
                             % (sid, dist))
    if checked == 0:
        warns.append("图像层跳过：storyboards-dir 下没有可读的分镜图")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project-json", required=True)
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--storyboards-dir", default=None)
    ap.add_argument("--sheets-dir", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    project = json.load(open(args.project_json, encoding="utf-8"))
    plan = json.load(open(args.script_plan, encoding="utf-8"))
    prompts = json.load(open(args.prompts, encoding="utf-8"))
    if plan.get("video_units") or plan.get("units"):
        # reference_video 的 @ 引用与逐句说话人绑定统一由 audit_h3_prompt 负责：
        # - 每个出场角色必须有 @[角色名]（否则没有参考图，会被复制/换脸）
        # - 每条台词必须点名同框的人闭嘴
        # 不要在这里重复实现，避免两套逻辑再次交接漏项。
        msg = ("N/A：reference_video 的角色锚点/逐句说话人由 "
               "audit_h3_prompt.py 检查（run_gates 的 h3_prompt、run_videos 提交前都会跑）。")
        print(json.dumps({"status": "na", "message": msg}, ensure_ascii=False, indent=1)
              if args.json else msg)
        raise SystemExit(0)
    fails, warns = [], []

    chars = project.get("characters") or {}
    wardrobe = {n: wardrobe_of((v or {}).get("description", "")) for n, v in chars.items()}
    # 没有可抽服装词的角色（如连母只闻其声）不参与锁面检查
    wardrobe = {n: v for n, v in wardrobe.items() if v}

    for s in plan.get("scenes") or []:
        sid = s.get("scene_id")
        p = prompts.get(sid) or {}
        text = _text_of(p)
        anchors = set(ANCHOR_RE.findall(text))
        expected = [c for c in (s.get("characters_in_scene") or []) if c in wardrobe]
        detail = any(h in text for h in ("一只", "手", "手指", "袖口", "背影", "手臂", "臂弯"))
        for c in expected:
            if c not in anchors and c not in text:
                if detail:
                    warns.append("%s 细节镜未绑「%s」全身参考（手/袖口入画），确认不需要换脸保护"
                                 % (sid, c))
                else:
                    fails.append("%s 出场角色「%s」没有参考锚 @[%s]" % (sid, c, c))
            if not any(w in text for w in wardrobe[c]):
                fails.append("%s 出场角色「%s」没写住服装锁面（可选：%s）"
                             % (sid, c, "、".join(wardrobe[c][:4])))
        extra = anchors - set(s.get("characters_in_scene") or [])
        if extra and not any(k in text for k in ("合照", "照片")):
            warns.append("%s 绑定了不在本镜的角色：%s" % (sid, "、".join(sorted(extra))))

    if args.storyboards_dir and args.sheets_dir:
        image_checks(args, plan, prompts, fails, warns)

    payload = {"shots": len(plan.get("scenes") or []), "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("角色一致性审计")
        print("=" * 68)
        print("镜头 %d ｜ 角色锁面 %d 个" % (payload["shots"], len(wardrobe)))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
