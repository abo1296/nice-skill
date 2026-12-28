#!/usr/bin/env python
"""资产图人工签收 + 证件类道具的强制文本契约（v3.6.70）。

为什么要有：
  v4 的 `props/身份证.png` 被画成了男性证件照，但资产卡的 description 是
  「照片只保留色块」——文字没错、图错了。`audit_asset_cards.py` 只查文字，
  像素验收又靠人眼扫，结果一路放行，污染了 E1S15–19。

本脚本管两件机器能管的事：
  1. **证件类道具的文本契约**：必须写清归属角色 + 「不出现可辨认人脸」+ 负向词。
     这样在生成之前就把「模型会自己补一张脸」的概率压下去。
  2. **资产签收表**：每张 `*_sheet` 必须在 `build/asset_signoff.json` 里
     显式 `reviewed=true` 且 `identity_ok=true`；没签收 = FAIL。
     签收表把「我看过了」变成可检查的记录，避免默默跳过。

用法：
  python scripts/audit_asset_review.py --project <项目> --init-signoff
  python scripts/audit_asset_review.py --project <项目> --emit-review build/asset_review.md
  python scripts/audit_asset_review.py --project <项目>            # 有 FAIL → exit 1
  python scripts/audit_asset_review.py --project <项目> --json
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import urllib.request

DEFAULT_ARCREEL_ROOT = os.environ.get(
    "ARCREEL_PROJECTS_ROOT", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy", "projects", "projects"))
YUNET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/"
             "face_detection_yunet/face_detection_yunet_2023mar.onnx")
DOC_PAT = re.compile(
    r"身份证|证件|护照|驾照|工牌|学生证|户口本|社保卡|医保卡|通行证|签证"
    r"|档案|工作证|出入证|介绍信|证明")
FACE_CLAUSE = re.compile(r"不出现可辨认人脸|不出现人脸|无可辨认人脸|照片区为空白|照片区为纯色|照片区为浅色色块")
GENDER_PAT = re.compile(r"(男|女)性?")


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def find_project_json(project):
    for p in (os.path.join(project, "project.json"),
              os.path.join(project, "build", "project.json")):
        if os.path.isfile(p):
            return p
    return None


def find_sheet(sheet, project, name, arcreel_root, assets_root=None):
    if not sheet:
        return None
    candidates = []
    if assets_root:
        candidates.append(os.path.join(assets_root, sheet))
    candidates.append(os.path.join(project, sheet))
    root = os.path.join(arcreel_root, name)
    if os.path.isdir(root):
        candidates.append(os.path.join(root, sheet))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return candidates[-1]


def _iter_derivatives(item):
    """角色/道具的衍生图：dict 或 list 都兼容。"""
    data = item.get("derivatives") or {}
    if isinstance(data, dict):
        for key, val in data.items():
            if isinstance(val, dict):
                path = (val.get("image") or val.get("path") or val.get("file")
                        or val.get("sheet"))
                if path:
                    yield key, path, val.get("description") or ""
            elif isinstance(val, str) and val:
                yield key, val, ""
    elif isinstance(data, list):
        for i, val in enumerate(data):
            if isinstance(val, dict):
                path = (val.get("image") or val.get("path") or val.get("file")
                        or val.get("sheet"))
                if path:
                    yield val.get("name") or str(i), path, val.get("description") or ""
            elif isinstance(val, str) and val:
                yield str(i), val, ""


def iter_assets(pj):
    """产出 (kind, name, sheet_field, sheet, description, extra)。"""
    for kind, key in (("character", "characters"), ("scene", "scenes"),
                      ("prop", "props")):
        for name, item in (pj.get(key) or {}).items():
            if not isinstance(item, dict):
                continue
            desc = item.get("description") or ""
            sheet = (item.get("character_sheet") if kind == "character"
                     else item.get("scene_sheet") if kind == "scene"
                     else item.get("prop_sheet"))
            yield kind, name, sheet, desc, item
            for dname, dpath, ddesc in _iter_derivatives(item):
                yield (kind + "_derivative", "%s / %s" % (name, dname),
                       dpath, ddesc or desc, item)


def gender_of(desc):
    m = GENDER_PAT.search(desc[:40])
    return m.group(1) if m else ""


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def card_sha256(kind, name, desc, item):
    """资产卡文字指纹：卡片描述变了，旧签收也要作废。"""
    payload = json.dumps(dict(kind=kind, name=name, description=desc,
                              linked_character=item.get("linked_character") or ""),
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _face_model_path():
    base = os.environ.get("NICE_SKILL_MODEL_DIR")
    if not base:
        base = os.path.join(os.environ.get("LOCALAPPDATA") or
                            os.path.expanduser("~/.cache"),
                            "nice-skill", "models")
    return os.path.join(base, "face_detection_yunet_2023mar.onnx")


def load_face_detector():
    """YuNet 人脸检测；没有模型就下载，失败则返回 (None, 原因)。"""
    try:
        import cv2
    except Exception as exc:  # noqa: BLE001
        return None, "cv2 不可用（%s）" % exc
    if not hasattr(cv2, "FaceDetectorYN"):
        return None, "cv2 版本不支持 FaceDetectorYN"
    path = _face_model_path()
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            urllib.request.urlretrieve(YUNET_URL, path)
        except Exception as exc:  # noqa: BLE001
            return None, "YuNet 模型下载失败（%s）" % exc

    # 模型指纹：首次下载后写 sidecar；支持用环境变量显式钉死 sha256
    digest = file_sha256(path)
    sidecar = path + ".sha256"
    expected = (os.environ.get("NICE_SKILL_FACE_MODEL_SHA256") or "").strip().lower()
    if not expected and os.path.isfile(sidecar):
        try:
            with open(sidecar, "r", encoding="utf-8") as fh:
                expected = fh.read().strip().lower()
        except OSError:
            expected = ""
    if expected and digest != expected:
        return None, "YuNet 模型 sha256 不匹配（拒绝加载，删掉模型后重下）"
    if not expected:
        try:
            with open(sidecar, "w", encoding="utf-8") as fh:
                fh.write(digest + "\n")
        except OSError:
            pass

    try:
        det = cv2.FaceDetectorYN.create(path, "", (320, 320), 0.9, 0.3, 5000)
        return det, ""
    except Exception as exc:  # noqa: BLE001
        return None, "YuNet 初始化失败（%s）" % exc


def count_faces(det, path):
    import cv2
    import numpy as np
    # cv2.imread 在 Windows 上读不了中文路径，必须走 fromfile + imdecode
    try:
        data = np.fromfile(path, dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:  # noqa: BLE001
        return -1
    if img is None:
        return -1
    h, w = img.shape[:2]
    scale = min(1.0, 1024.0 / max(w, h))
    if scale < 1.0:
        img = cv2.resize(img, (int(w * scale), int(h * scale)))
        h, w = img.shape[:2]
    det.setInputSize((w, h))
    _ret, faces = det.detect(img)
    return 0 if faces is None else len(faces)


def write_html(path, rows):
    out = ["<!doctype html><meta charset='utf-8'>",
           "<title>资产核对清单</title>",
           "<style>body{font-family:sans-serif;max-width:1200px;margin:24px auto;}"
           ".card{display:flex;gap:16px;border:1px solid #ddd;padding:12px;margin:12px 0;}"
           ".card img{max-width:360px;max-height:360px;object-fit:contain;}"
           ".bad{color:#b00}.ok{color:#080}.warn{color:#a60}</style>",
           "<h1>资产核对清单</h1>",
           "<p>逐张确认身份 / 性别 / 年龄 / 关键道具；勾选后点底部按钮，"
           "把导出的 JSON 覆盖保存为 <code>build/asset_signoff.json</code>。</p>",
           "<button onclick='exportJSON()'>生成 JSON</button> "
           "<button onclick='saveFile()'>保存到文件</button> "
           "<a id='dl' download='asset_signoff.json'>下载</a>",
           "<textarea id='out' rows='6' style='width:100%;margin-top:8px'></textarea>"]
    for r in rows:
        cls = {"ok": "ok", "warn": "warn", "fail": "bad"}.get(r["status"], "")
        img = ""
        if r.get("path") and os.path.isfile(r["path"]):
            uri = "file:///" + os.path.abspath(r["path"]).replace("\\", "/")
            img = "<img src='%s'>" % html.escape(uri)
        key = html.escape(r.get("sheet") or r["name"], quote=True)
        sha = html.escape(r.get("sha256") or "", quote=True)
        card = html.escape(r.get("card_sha256") or "", quote=True)
        entry = r.get("entry") or {}
        rev = " checked" if entry.get("reviewed") else ""
        idok = " checked" if entry.get("identity_ok") else ""
        note = html.escape(entry.get("note") or "", quote=True)
        out.append(
            "<div class='card' data-key='%s' data-sha='%s' data-card='%s'>%s<div>"
            "<h3>%s｜%s</h3><p class='%s'>状态：%s</p><p>%s</p>"
            "<p><code>%s</code></p>"
            "<label><input type='checkbox' class='rev'%s> 看过图</label> "
            "<label><input type='checkbox' class='id'%s> 身份/性别/年龄一致</label>"
            "<br><input class='note' placeholder='备注' value='%s' style='width:100%%'>"
            "</div></div>" % (
                key, sha, card, img, html.escape(r["kind"]), html.escape(r["name"]),
                cls, html.escape(r["status"]),
                html.escape("；".join(r["notes"]) or "-"),
                html.escape(r.get("sheet", "")), rev, idok, note))
    out.append(
        "<script>function exportJSON(){const a={};"
        "document.querySelectorAll('.card').forEach(c=>{"
        "a[c.dataset.key]={reviewed:c.querySelector('.rev').checked,"
        "identity_ok:c.querySelector('.id').checked,"
        "sha256:c.dataset.sha,card_sha256:c.dataset.card,"
        "note:c.querySelector('.note').value};});"
        "const t=JSON.stringify({definition:'reviewed=看过图；identity_ok=身份/性别/年龄一致；sha256=图片指纹；card_sha256=资产卡文字指纹',assets:a},null,2);"
        "document.getElementById('out').value=t;"
        "document.getElementById('dl').href=URL.createObjectURL(new Blob([t],{type:'application/json'}));}"
        "async function saveFile(){const t=document.getElementById('out').value;"
        "if(!t){alert('先点生成 JSON');return;}"
        "if(window.showSaveFilePicker){try{const h=await window.showSaveFilePicker({"
        "suggestedName:'asset_signoff.json',types:[{description:'JSON',"
        "accept:{'application/json':['.json']}}]});const w=await h.createWritable();"
        "await w.write(t);await w.close();alert('已保存');}catch(e){}}"
        "else{document.getElementById('dl').click();}}</script>")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out))
    print("HTML 核对清单：%s" % os.path.abspath(path))


def check_doc_prop(desc, item, characters):
    """证件类道具：归属角色 + 无脸条款 + 负向词，三条都缺就 FAIL。"""
    problems = []
    linked = (item.get("linked_character") or "").strip()
    if not linked:
        for cname in characters:
            if cname and cname in desc:
                linked = cname
                break
    if not linked:
        problems.append("未声明归属角色（补 linked_character 或在 description 里写角色名）")
    if not FACE_CLAUSE.search(desc):
        problems.append("缺「照片区无脸」条款（写「不出现可辨认人脸」或「照片区为空白」）")
    avoid = ""
    if "避免：" in desc:
        avoid = desc.split("避免：", 1)[1]
    if not re.search(r"人脸|人像|照片|面孔", avoid):
        problems.append("负向词缺「人脸/人像/照片/面孔」")
    return linked, problems


def main():
    ap = argparse.ArgumentParser(description="资产图签收 + 证件道具文本契约")
    ap.add_argument("--project", required=True, help="工作目录或 ArcReel 项目目录")
    ap.add_argument("--assets-root", default=None,
                    help="资产图根目录（工作目录名与 ArcReel 项目名不一致时用）")
    ap.add_argument("--signoff", default=None,
                    help="签收表路径（默认 <project>/build/asset_signoff.json）")
    ap.add_argument("--emit-review", default=None,
                    help="输出人工核对清单 md")
    ap.add_argument("--emit-html", default=None,
                    help="输出带缩略图的 HTML 核对清单")
    ap.add_argument("--no-face-check", action="store_true",
                    help="跳过 YuNet 人脸检测（道具图出现人脸 = FAIL）")
    ap.add_argument("--allow-missing-face-model", action="store_true",
                    help="模型下载失败时只 WARN（默认 FAIL，防止检查静默消失）")
    ap.add_argument("--refresh-hashes", action="store_true",
                    help="刷新图片/卡片指纹；内容有变化的条目自动重置为未签收（防绕过审核）")
    ap.add_argument("--init-signoff", action="store_true",
                    help="写出签收表模板（全部 reviewed=false）")
    ap.add_argument("--strict", action="store_true", help="WARN 也升 FAIL")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    project_dir = os.path.abspath(args.project)
    pj_path = find_project_json(project_dir)
    if not pj_path:
        print("❌ 找不到 project.json（--project 下或 build/ 下）")
        return 1
    pj = load_json(pj_path)
    pj_dir = os.path.dirname(pj_path)
    project_name = os.path.basename(pj_dir)
    project_root = pj_dir
    if project_name == "build":
        project_root = os.path.dirname(pj_dir)
        project_name = os.path.basename(project_root)
    arcreel_root = os.environ.get("ARCREEL_PROJECTS_ROOT", DEFAULT_ARCREEL_ROOT)

    # 新口径统一落 build/asset_signoff.json；旧项目根目录的签收表继续兼容。
    default_signoff = os.path.join(project_root, "build", "asset_signoff.json")
    legacy_signoff = os.path.join(project_root, "asset_signoff.json")
    if not args.signoff and not os.path.isfile(default_signoff) and os.path.isfile(legacy_signoff):
        default_signoff = legacy_signoff
    signoff_path = args.signoff or default_signoff
    signoff = {}
    if os.path.isfile(signoff_path):
        try:
            signoff = load_json(signoff_path).get("assets", {})
        except Exception as exc:  # noqa: BLE001
            print("❌ 签收表读不了：%s (%s)" % (signoff_path, exc))
            return 1

    characters = list((pj.get("characters") or {}).keys())
    assets = list(iter_assets(pj))
    fails, warns, rows = [], [], []
    detector, face_err = (None, "disabled") if args.no_face_check else load_face_detector()
    if face_err and not args.no_face_check:
        msg = "人脸检测不可用：%s" % face_err
        if args.allow_missing_face_model:
            warns.append(msg + "（--allow-missing-face-model 降级为 WARN）")
        else:
            fails.append(msg + "（装模型/联网，或显式 --no-face-check）")

    for kind, name, sheet, desc, item in assets:
        row = dict(kind=kind, name=name, sheet=sheet or "", desc=desc, path="",
                   gender=gender_of(desc), status="ok", notes=[])
        if not sheet:
            row["status"] = "fail"
            row["notes"].append("缺 *_sheet 路径")
            fails.append("%s「%s」缺 sheet 路径" % (kind, name))
            rows.append(row)
            continue
        path = find_sheet(sheet, os.path.dirname(pj_path), project_name,
                          arcreel_root, args.assets_root)
        if not os.path.isfile(path):
            row["status"] = "fail"
            row["notes"].append("图片不存在: %s" % sheet)
            fails.append("%s「%s」图片不存在: %s" % (kind, name, sheet))
            rows.append(row)
            continue
        row["path"] = path
        cur_hash = file_sha256(path)
        row["sha256"] = cur_hash
        cur_card = card_sha256(kind, name, desc, item)
        row["card_sha256"] = cur_card

        # 0) 人脸检测：道具图不该有人脸（v4 身份证男性照就栽在这）
        if detector:
            faces = count_faces(detector, path)
            row["faces"] = faces
            if faces < 0:
                row["status"] = "fail"
                row["notes"].append("图片读取失败，人脸检测未执行")
                fails.append("%s「%s」图片读取失败，人脸检测未执行" % (kind, name))
            elif faces > 0:
                row["notes"].append("检测到 %d 张人脸" % faces)
            if kind.startswith("prop") and faces > 0:
                row["status"] = "fail"
                fails.append("道具「%s」图里检测到 %d 张人脸（道具图不该出现人）"
                             % (name, faces))
            elif kind.startswith("character") and faces == 0:
                msg = "角色「%s」未检测到人脸（确认不是背影/三视图）" % name
                row["notes"].append(msg)
                if args.strict:
                    row["status"] = "fail"
                    fails.append(msg)
                elif row["status"] == "ok":
                    row["status"] = "warn"
                    warns.append(msg)

        # 1) 证件类道具文本契约
        if kind.startswith("prop") and DOC_PAT.search(name + desc):
            linked, problems = check_doc_prop(desc, item, characters)
            row["notes"].append("归属角色: %s" % (linked or "未声明"))
            if problems:
                row["status"] = "fail"
                row["notes"].extend(problems)
                fails.append("%s「%s」: %s" % (kind, name, "；".join(problems)))

        # 2) 签收（必须绑定图片指纹，图变了签收自动作废）
        entry = signoff.get(sheet) or signoff.get(name) or {}
        row["entry"] = entry
        reviewed = bool(entry.get("reviewed"))
        identity_ok = bool(entry.get("identity_ok"))
        stored = (entry.get("sha256") or "").strip()
        if not (reviewed and identity_ok):
            row["status"] = "fail"
            row["notes"].append("未签收（reviewed/identity_ok 必须都为 true）")
            fails.append("%s「%s」未签收" % (kind, name))
        elif not stored:
            row["status"] = "fail"
            row["notes"].append("签收表无图片指纹（旧格式），请重新签收")
            fails.append("%s「%s」签收表无 sha256，请重跑 --init-signoff 并重新签收"
                         % (kind, name))
        elif stored != cur_hash:
            row["status"] = "fail"
            row["notes"].append("图片已变更（sha256 不匹配），签收失效")
            fails.append("%s「%s」图片已变更，签收失效，请重看后重新签收"
                         % (kind, name))
        else:
            stored_card = (entry.get("card_sha256") or "").strip()
            if not stored_card:
                row["status"] = "fail"
                row["notes"].append("签收表无卡片指纹（旧格式），请重新签收")
                fails.append("%s「%s」签收表无 card_sha256，请重新签收"
                             % (kind, name))
            elif stored_card != cur_card:
                row["status"] = "fail"
                row["notes"].append("资产卡文字已变更，签收失效")
                fails.append("%s「%s」资产卡描述已变更，签收失效，请重看后重新签收"
                             % (kind, name))
        if entry.get("note"):
            row["notes"].append("签收备注: %s" % entry["note"])

        # 3) 角色卡：必须有性别/年龄段描述（身份错人的上游根因之一）
        if kind.startswith("character"):
            if not re.search(r"\d{1,2}\s*岁", desc):
                msg = "角色卡缺年龄（如「22岁女性」）"
                row["status"] = "fail" if args.strict else "warn"
                row["notes"].append(msg)
                (fails if args.strict else warns).append("%s「%s」%s" % (kind, name, msg))
            elif not row["gender"]:
                msg = "角色卡缺性别（男/女）"
                row["status"] = "fail" if args.strict else "warn"
                row["notes"].append(msg)
                (fails if args.strict else warns).append("%s「%s」%s" % (kind, name, msg))
        rows.append(row)

    if args.init_signoff:
        template = {"definition": "reviewed=看过图；identity_ok=身份/性别/年龄与卡片一致；"
                                  "sha256=图片指纹；card_sha256=资产卡文字指纹；"
                                  "任一变化签收自动作废",
                    "assets": {}}
        for kind, name, sheet, desc, item in assets:
            if sheet:
                p = find_sheet(sheet, os.path.dirname(pj_path), project_name,
                               arcreel_root, args.assets_root)
                sha = file_sha256(p) if os.path.isfile(p) else ""
                template["assets"][sheet] = {
                    "reviewed": False, "identity_ok": False,
                    "sha256": sha,
                    "card_sha256": card_sha256(kind, name, desc, item),
                    "note": ""}
        os.makedirs(os.path.dirname(signoff_path), exist_ok=True)
        with open(signoff_path, "w", encoding="utf-8") as fh:
            json.dump(template, fh, ensure_ascii=False, indent=2)
        print("签收表模板：%s（共 %d 张，逐条改 reviewed/identity_ok=true）"
              % (signoff_path, len(template["assets"])))

    if args.refresh_hashes:
        data = load_json(signoff_path) if os.path.isfile(signoff_path) else None
        data = data or {"assets": {}}
        data.setdefault("assets", {})
        n = resets = 0
        for r in rows:
            if r.get("sha256") and r.get("sheet"):
                entry = data["assets"].setdefault(r["sheet"], {})
                changed = (entry.get("sha256") != r["sha256"]
                           or entry.get("card_sha256") != r.get("card_sha256", ""))
                entry["sha256"] = r["sha256"]
                entry["card_sha256"] = r.get("card_sha256", "")
                if changed:
                    # 指纹变了 = 内容变了，旧签收必须作废，否则就是绕过审核
                    entry["reviewed"] = False
                    entry["identity_ok"] = False
                    resets += 1
                n += 1
        os.makedirs(os.path.dirname(signoff_path), exist_ok=True)
        with open(signoff_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        print("已刷新 %d 张指纹；其中 %d 张内容有变化，已重置为未签收：%s"
              % (n, resets, signoff_path))
        return 0

    if args.emit_review:
        lines = ["# 资产人工核对清单", "",
                 "> 逐张看图，确认人物身份 / 性别 / 年龄 / 关键道具形状与卡片一致；",
                 "> 确认后在 `asset_signoff.json` 里把 `reviewed` 与 `identity_ok` 改成 true。", "",
                 "| 类型 | 名称 | 图片 | 年龄/性别 | 状态 | 说明 |",
                 "|---|---|---|---|---|---|"]
        for r in rows:
            lines.append("| %s | %s | `%s` | %s | %s | %s |" % (
                r["kind"], r["name"], r["sheet"], r["gender"] or "-",
                r["status"], "；".join(r["notes"]).replace("|", "\\|")))
        os.makedirs(os.path.dirname(os.path.abspath(args.emit_review)),
                    exist_ok=True)
        with open(args.emit_review, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        print("核对清单：%s" % os.path.abspath(args.emit_review))

    if args.emit_html:
        write_html(args.emit_html, rows)

    for msg in warns:
        print("⚠️  WARN %s" % msg)
    for msg in fails:
        print("❌ FAIL %s" % msg)

    summary = dict(assets=len(rows), fail=len(fails), warn=len(warns))
    print("资产：%d ｜ FAIL %d ｜ WARN %d" % (summary["assets"], summary["fail"],
                                             summary["warn"]))
    if args.json:
        print(json.dumps(dict(summary=summary,
                              rows=[dict(kind=r["kind"], name=r["name"],
                                         sheet=r["sheet"], status=r["status"],
                                         notes=r["notes"]) for r in rows]),
                         ensure_ascii=False, indent=2))
    return 1 if fails else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
