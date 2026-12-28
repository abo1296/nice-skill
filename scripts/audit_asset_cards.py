# -*- coding: utf-8 -*-
"""资产卡审计：角色 / 场景 / 道具的 description 是否够格进 generate_assets（v3.6.48）。

背景：LibTV 103 个公开案例里，资产不是随手一句描述，而是一套「结构化小传」：
  角色 → 年龄/身高体型/发型/面部肤色/服装/特征
  场景 → 空间类型/前中后景/光线/时间天气/氛围
  道具 → 材质/尺寸/颜色/状态特征

ArcReel 自己会拼 title + layout + guard + Avoid；所以 description **只写事实**，
不要重复「三视图 / 纯白背景 / 资产图 / 9:16」这类版式词，否则会和内置 layout 打架。

用法：
  python audit_asset_cards.py --project <项目目录>
  python audit_asset_cards.py --project <项目目录> --strict
  python audit_asset_cards.py --project <项目目录> --stage post --require-sheet
退出码：0 无 FAIL；--strict 时 WARN 也升 FAIL。
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

SHEET_FIELDS = {"characters": "character_sheet", "scenes": "scene_sheet",
                "props": "prop_sheet", "products": "product_sheet"}

LAYOUT_WORDS = ("三视图", "四视图", "六视图", "资产图", "纯白背景", "纯白色",
                "网格", "9:16", "16:9", "水平排列", "多角度展示图")
PEOPLE_WORDS = ("有人", "人影", "人物", "人群", "路人", "背影", "剪影", "倒影")
TEXT_WORDS = ("文字", "招牌", "标语", "屏幕", "字幕")

CHAR_DIMS = {
    "年龄": ("年龄", r"\d+\s*岁", "青年", "中年", "少年", "少女", "老人", "儿童", "成年"),
    "身高体型": ("身高", "体型", "身材", "cm", "厘米", "魁梧", "瘦", "胖", "匀称"),
    "发型": ("发型", "短发", "长发", "卷发", "直发", "马尾", "辫", "光头", "刘海", "鬓", "发色"),
    "面部肤色": ("脸", "面", "肤", "瞳", "眼", "眉", "五官"),
    "服装": ("穿", "服装", "衣", "裤", "裙", "鞋", "外套", "袍", "制服", "卫衣", "衬衫"),
    "特征": ("特征", "疤", "痣", "纹身", "配饰", "耳环", "眼镜", "胡须", "妆", "习惯", "眼神"),
}
CHAR_CORE = ("面部肤色", "服装")
#: 角色衍生只写「相对本体的变化」，不重写完整小传。
DERIVATIVE_CHANGE_WORDS = (
    "变成", "变为", "改为", "换成", "穿上", "换上", "脱下", "摘下", "戴上",
    "战损", "受伤", "伤口", "血迹", "破损", "撕裂", "湿透", "沾满", "泥污",
    "变老", "年轻", "年龄", "发型", "换装", "形态", "状态", "黑化", "觉醒",
    "侵蚀", "裂纹", "灰尘", "盔甲", "战甲", "制服", "睡衣", "病号服",
)
DERIVATIVE_BASE_DIMS = ("身高", "体型", "发型", "面部", "肤色", "服装", "特征")

SCENE_DIMS = {
    "空间类型": ("室内", "室外", "街道", "房间", "大厅", "走廊", "门口", "山坡", "田野",
                 "车站", "办公室", "仓库", "殿", "院", "楼", "店", "车", "宿舍", "卧室",
                 "客厅", "楼道", "电梯", "教室", "食堂", "咖啡馆", "餐厅", "商场",
                 "医院", "警局", "镜前", "镜面", "阳台", "天台"),
    "前中后景": ("前景", "中景", "背景", "陈设", "摆放", "堆", "桌", "椅", "墙", "窗", "门"),
    "光线": ("光", "灯", "阳光", "月光", "逆光", "侧光", "色温", "K", "亮"),
    "时间天气": ("夜", "日", "清晨", "黄昏", "雨", "雪", "雾", "阴", "晴", "傍晚", "晨"),
    "氛围": ("氛围", "压抑", "安静", "温暖", "冷清", "紧张", "荒凉", "拥挤", "空旷"),
}
SCENE_CORE = ("空间类型", "光线")
# 空间类型兜底：描述里出现室内锚点也算（很多镜头只写「镜前/柜子/地板」）。
SCENE_INTERIOR_HINTS = ("墙", "窗", "地板", "床", "桌", "柜", "镜", "门", "帘")

PROP_DIMS = {
    "材质": ("材质", "木", "金属", "铁", "塑料", "纸", "布", "玻璃", "陶瓷", "皮", "面料", "石"),
    "尺寸": ("尺寸", "大小", "约", "cm", "厘米", "mm", "米", "宽", "高", "长"),
    "颜色": ("色", "白", "黑", "红", "蓝", "灰", "金", "银", "透明"),
    "状态特征": ("磨损", "划痕", "折痕", "撕", "缺", "旧", "污", "标", "字", "图案",
                 "完整", "破损", "裂纹", "亮", "不可读", "版式", "照片", "磨旧"),
}
# 现代道具的材质往往不言自明（手机/证件卡），硬要求会误伤；材质降为 WARN，
# 颜色 + 状态才是「能被画出来」的硬信息。
PROP_CORE = ("颜色", "状态特征")


def _load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _desc(entry):
    if isinstance(entry, dict):
        return str(entry.get("description") or "").strip()
    return ""


def _has(text, words):
    return any(re.search(w, text) if w.startswith("\\d") else (w in text) for w in words)


def _dim_report(kind, text, dims, core):
    fails, warns = [], []
    for label, words in dims.items():
        if not _has(text, words):
            (fails if label in core else warns).append("缺「%s」" % label)
    if len(re.sub(r"\s", "", text)) < 30:
        warns.append("描述过短（<30 字），资产图容易丢细节")
    if len(text) > 400:
        warns.append("描述过长（>400 字），可能把版式/layout 写进来了")
    hit = [w for w in LAYOUT_WORDS if w in text]
    if hit:
        warns.append("出现版式词：%s（ArcReel 已自带 layout，容易打架）" % "、".join(hit[:4]))
    return fails, warns


def _derivative_report(text, base_text=""):
    """角色衍生只写「相对本体的变化」；不重写完整小传。"""
    fails, warns = [], []
    stripped = re.sub(r"\s", "", text)
    if not stripped:
        return ["衍生 description 为空"], warns
    if base_text and stripped == re.sub(r"\s", "", base_text):
        warns.append("与本体描述完全相同；衍生应只写相对变化")
        return fails, warns
    if len(stripped) > 260:
        warns.append("衍生描述过长（>260 字），应只写相对本体的变化")
    if not any(w in text for w in DERIVATIVE_CHANGE_WORDS):
        warns.append("看不出改了什么（衍生描述应写相对本体的变化）")
    dims = sum(1 for w in DERIVATIVE_BASE_DIMS if w in text)
    if dims >= 3:
        warns.append("像在重写完整小传（出现 %d 个本体维度）；衍生只写变化" % dims)
    return fails, warns


def audit(project_dir, strict=False, require_sheet=False):
    project_dir = Path(project_dir)
    project = _load(project_dir / "project.json")
    style = str(project.get("style") or "")
    profile = str(project.get("production_profile") or "")
    findings = {}
    total = {"fail": 0, "warn": 0}

    def record(kind, name, fails, warns, sheet_ok=None):
        rec = {"kind": kind, "fails": fails, "warns": warns}
        if sheet_ok is not None:
            rec["sheet_ok"] = sheet_ok
        if fails:
            total["fail"] += 1
        if warns:
            total["warn"] += 1
        findings["%s:%s" % (kind, name)] = rec

    for table, sheet_field in SHEET_FIELDS.items():
        for name, entry in (project.get(table) or {}).items():
            text = _desc(entry)
            if not text:
                record(table, name, ["description 为空"], [])
                continue
            if table == "characters":
                fails, warns = _dim_report("character", text, CHAR_DIMS, CHAR_CORE)
                if profile in ("short_drama", "commercial_tvc") and style \
                        and not any(w in style for w in ("真人", "实拍", "电影", "写实")):
                    warns.append("项目 style 没有「真人/实拍」强锚，角色可能渲成插画")
            elif table == "scenes":
                fails, warns = _dim_report("scene", text, SCENE_DIMS, SCENE_CORE)
                if "缺「空间类型」" in fails and any(w in text for w in SCENE_INTERIOR_HINTS):
                    fails.remove("缺「空间类型」")
                hit = [w for w in PEOPLE_WORDS if w in text]
                if hit:
                    warns.append("场景描述出现人物词：%s（ArcReel 场景守卫要求空镜）" % "、".join(hit[:4]))
                hit = [w for w in TEXT_WORDS if w in text]
                if hit:
                    warns.append("场景描述出现文字词：%s（烧字风险，生成后看抽帧）" % "、".join(hit[:4]))
            elif table == "props":
                fails, warns = _dim_report("prop", text, PROP_DIMS, PROP_CORE)
                hit = [w for w in TEXT_WORDS if w in text]
                if hit:
                    warns.append("道具描述出现文字词：%s（确认是否真要画字）" % "、".join(hit[:4]))
            else:
                fails, warns = [], []
            sheet_ok = None
            if require_sheet:
                rel = (entry or {}).get(sheet_field)
                sheet_ok = bool(rel) and (project_dir / rel).is_file()
                if not sheet_ok:
                    fails.append("登记了 %s 但文件不存在：%s" % (sheet_field, rel))
            record(table, name, fails, warns, sheet_ok)

            # 角色衍生：description 是「相对本体的变化」，不是第二份完整小传。
            derivs = (entry or {}).get("derivatives") if table == "characters" else None
            if isinstance(derivs, dict):
                for dname, dentry in derivs.items():
                    dtext = _desc(dentry)
                    dfails, dwarns = _derivative_report(dtext, text)
                    dsheet_ok = None
                    if require_sheet:
                        rel = (dentry or {}).get(sheet_field)
                        dsheet_ok = bool(rel) and (project_dir / rel).is_file()
                        if not dsheet_ok:
                            dfails.append("登记了 %s 但文件不存在：%s" % (sheet_field, rel))
                    record("character_derivative", "%s/%s" % (name, dname),
                           dfails, dwarns, dsheet_ok)

    if strict:
        for key, rec in findings.items():
            if rec["warns"]:
                rec["fails"].extend(rec["warns"])
                rec["warns"] = []
                total["warn"] -= 1
                total["fail"] += 1
    total["fail"] = sum(1 for r in findings.values() if r["fails"])
    total["warn"] = sum(1 for r in findings.values() if r["warns"])
    return {"project": project_dir.name, "production_profile": profile,
            "style": style, "items": findings, "summary": total,
            "strict": strict}


def main():
    ap = argparse.ArgumentParser(description="资产卡审计（角色/场景/道具）")
    ap.add_argument("--project", required=True, help="项目目录（含 project.json）")
    ap.add_argument("--strict", action="store_true", help="WARN 也升 FAIL")
    ap.add_argument("--require-sheet", action="store_true",
                    help="检查 sheet 文件是否真实存在（用在生成后）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    project_dir = Path(args.project)
    if not (project_dir / "project.json").is_file():
        raise SystemExit("找不到 %s" % (project_dir / "project.json"))
    report = audit(project_dir, args.strict, args.require_sheet)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("资产卡审计｜%s" % report["project"])
        print("=" * 68)
        for key, rec in report["items"].items():
            if not rec["fails"] and not rec["warns"]:
                continue
            kind, name = key.split(":", 1)
            if rec["fails"]:
                print("  ❌ %-6s %-20s %s" % (kind, name[:20], "；".join(rec["fails"])))
            elif rec["warns"]:
                print("  ⚠️  %-6s %-20s %s" % (kind, name[:20], "；".join(rec["warns"])))
        print("-" * 68)
        print("结果：%d FAIL / %d WARN%s"
              % (report["summary"]["fail"], report["summary"]["warn"],
                 "（strict）" if args.strict else ""))
        if args.out:
            print("报告：%s" % args.out)
    raise SystemExit(1 if report["summary"]["fail"] else 0)


if __name__ == "__main__":
    main()
