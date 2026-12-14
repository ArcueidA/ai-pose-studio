#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Su Zhiyi Workbench — ChatGPT Free Web Primary Generation Helper

Purely local asset staging & gallery ingestion helper:
1. `prepare`: Resolves a workbench 3-reference recipe (face + 3D pose + costume + scene + lighting),
   stages the 3 reference PNGs into the browser subagent's uploads directory in exact 1->2->3 order,
   and builds the exact workbench anti-studio smart prompt.
2. `ingest`: Ingests a PNG downloaded from the user's logged-in ChatGPT Free web session into
   `苏织意工作台_AI直出图库` with optional workbench optical grain (`apply_optical_realism`) and
   companion `.json` recipe metadata so the workbench gallery recognizes and backfills it natively.
"""

import argparse
import json
import os
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import server  # noqa: E402


def _clean_label(text: str) -> str:
    s = str(text or "").strip()
    parts = s.split(" ", 1)
    if len(parts) == 2 and len(parts[0]) <= 3 and not parts[0].isascii():
        return parts[1].strip()
    return s


def _build_pose_support_cue(pose_obj: dict) -> str:
    p_cat = str(pose_obj.get("category") or "")
    p_sys = str(pose_obj.get("system") or "")
    if "上半身" in p_sys:
        return "medium waist-up candid portrait framing with natural hand/head posture"
    if "坐" in p_cat:
        return (
            "seated naturally with realistic weight and gravity on an appropriate physical "
            "seat/step/bench/chair/sofa integrated naturally into the environment (NEVER floating in mid-air)"
        )
    if "蹲" in p_cat:
        return "crouching naturally with balanced foot contact and crisp ground contact shadow on the surface"
    return "standing/walking naturally with realistic shoe-to-ground contact shadow on the pavement/floor"


def resolve_recipe(
    face_id: str,
    pose_id: str,
    costume_id: str,
    scene_id: str = "auto",
    lighting_id: str = "auto",
    size: str = "1024x1536",
    use_depth: bool = False,
    custom_prompt: str = "",
) -> dict:
    cat = server.ensure_catalog_loaded()
    fid = face_id.replace(".webp", "").strip()
    cid = costume_id.replace(".webp", "").strip()
    pid = pose_id.replace(".webp", "").strip()

    face_obj = next((x for x in cat["portraits"] if x["id"] == fid), None)
    if not face_obj:
        raise ValueError(f"Unknown faceId: {fid}")

    cost_obj = next((x for x in cat["costumes"] if x["id"] == cid), None)
    if not cost_obj:
        raise ValueError(f"Unknown costumeId: {cid}")

    if not pid or pid.lower() == "auto":
        pid = cost_obj.get("recommendedPoseId") or cat["poses"][0]["id"]
    pose_obj = next((x for x in cat["poses"] if x["id"] == pid), None)
    if not pose_obj:
        raise ValueError(f"Unknown poseId: {pid}")

    valid_scenes = {s["id"]: s for s in server.SCENE_PRESETS if s["id"] != "auto"}
    resolved_scene_id = (
        cost_obj.get("recommendedSceneId") or "paris_sunlit"
        if (not scene_id or scene_id == "auto" or scene_id not in valid_scenes)
        else scene_id
    )
    scene_obj = valid_scenes.get(resolved_scene_id, server.SCENE_PRESETS[1])

    valid_lights = {m["id"]: m for m in server.LIGHTING_MODES if m["id"] != "auto"}
    resolved_light_id = (
        cost_obj.get("recommendedLightingId") or "raw_dappled_iphone"
        if (not lighting_id or lighting_id == "auto" or lighting_id not in valid_lights)
        else lighting_id
    )
    light_obj = valid_lights.get(resolved_light_id, server.LIGHTING_MODES[1])

    valid_sizes = {"1024x1536", "1024x1024", "1536x1024"}
    img_size = size if size in valid_sizes else "1024x1536"
    ratio_desc = (
        "square 1:1 (1024x1024)"
        if img_size == "1024x1024"
        else ("horizontal 3:2 (1536x1024)" if img_size == "1536x1024" else "vertical 2:3 (1024x1536)")
    )

    support_cue = _build_pose_support_cue(pose_obj)
    style_label = _clean_label(cost_obj.get("styleName") or cost_obj.get("category") or "当季穿搭")
    style_cue = cost_obj.get("styleActionCue") or "relaxed candid everyday body language matching the outfit vibe"

    if custom_prompt.strip():
        prompt = custom_prompt.strip()
    elif light_obj["id"] == "clean_catalog":
        prompt = (
            f"Generate a {ratio_desc} commercial fashion lookbook photograph using the 3 uploaded reference images in order "
            f"(Reference Image 1 = face, Reference Image 2 = 3D pose, Reference Image 3 = outfit) {scene_obj['prompt']}. "
            f"{light_obj['prompt']} Exact face and hairstyle from Reference Image 1 ({face_obj['id']}: 24-year-old East Asian "
            f"female model, {face_obj['hairDesc']}, natural skin pores; ignore her white tee), exact pose and camera angle from "
            f"Reference Image 2 ({pose_obj['id']}: {pose_obj['name']}, {pose_obj['angle']} view, {support_cue}; ignore its grey 3D mannequin surface), "
            f"wearing the 100% exact outfit and accessories from Reference Image 3 ({cost_obj['id']}: {cost_obj['fabricAnchor']}；"
            f"{cost_obj['structureAnchor']}；{cost_obj['negativeAnchor']}). Complete framing, no text, no watermark."
        )
    else:
        prompt = (
            f"Generate a {ratio_desc} image using the 3 uploaded reference images in order "
            f"(Reference Image 1 = face, Reference Image 2 = 3D pose, Reference Image 3 = outfit). "
            f"Raw unretouched candid {ratio_desc} everyday real-life photograph {scene_obj['prompt']}. "
            f"LIGHTING & CAMERA PHYSICS ({light_obj['tag']}): {light_obj['prompt']} "
            f"STYLE ATTITUDE & POSE GROUNDING ({style_label}): {style_cue}; {support_cue}. "
            f"SUBJECT & 3-REFERENCE LOCK: The woman MUST have the exact face, facial bone structure, and hairstyle from "
            f"Reference Image 1 ({face_obj['id']}: 24-year-old East Asian woman, {face_obj['hairDesc']}, authentic unretouched skin "
            f"with natural pores, subtle real under-eye/nasolabial shadow depth, and wind-loosened non-glowing stray hair strands; ignore her white tee), "
            f"in the exact body pose, limb placement, and camera angle of Reference Image 2 ({pose_obj['id']}: {pose_obj['name']}, "
            f"{pose_obj['angle']} view; ignore its grey 3D mannequin surface), wearing the 100% exact garment design, fabric weave, colors, "
            f"and accessories from Reference Image 3 ({cost_obj['id']}: {cost_obj['fabricAnchor']}；{cost_obj['structureAnchor']}；"
            f"{cost_obj['negativeAnchor']}). ANTI-STUDIO REALISM RULES: Strictly NO studio softbox, NO front beauty-dish or reflector "
            f"fill-light flattening the face, NO glowing golden rim-light halo around hair, NO airbrushed beauty-filter skin, NO symmetrical "
            f"creamy f/1.2 CGI bokeh; the model's face, arms, hair, and clothing MUST sit inside the exact same uneven environmental shadows, "
            f"cast self-shadows, ambient occlusion, and color temperature as the surrounding scene. Complete head-to-toe figure inside the "
            f"{ratio_desc.split()[1]} frame, natural handheld framing, no text, no watermark."
        )

    pose_src = pose_obj["depthPath"] if (use_depth and os.path.exists(pose_obj["depthPath"])) else pose_obj["path"]
    return {
        "engine": "chatgpt-free-web",
        "faceId": face_obj["id"],
        "poseId": pose_obj["id"],
        "costumeId": cost_obj["id"],
        "costumeName": cost_obj["name"],
        "sceneId": scene_obj["id"],
        "sceneName": scene_obj["name"],
        "lightingId": light_obj["id"],
        "lightingName": light_obj["name"],
        "size": img_size,
        "useDepth": bool(use_depth),
        "refPaths": {
            "face": face_obj["path"],
            "pose": pose_src,
            "costume": cost_obj["path"],
        },
        "prompt": prompt,
    }


def cmd_prepare(args):
    recipe = resolve_recipe(
        face_id=args.face,
        pose_id=args.pose,
        costume_id=args.costume,
        scene_id=args.scene,
        lighting_id=args.lighting,
        size=args.size,
        use_depth=args.use_depth,
        custom_prompt=args.custom_prompt or "",
    )

    staged = []
    if args.uploads_dir:
        up_dir = Path(args.uploads_dir)
        up_dir.mkdir(parents=True, exist_ok=True)
        files = [
            (Path(recipe["refPaths"]["face"]), f"ref1_face_{recipe['faceId']}.png"),
            (Path(recipe["refPaths"]["pose"]), f"ref2_pose_{recipe['poseId']}.png"),
            (Path(recipe["refPaths"]["costume"]), f"ref3_costume_{recipe['costumeId']}.png"),
        ]
        for src, fname in files:
            if not src.exists():
                raise FileNotFoundError(f"Reference image missing: {src}")
            dst = up_dir / fname
            Image.open(src).convert("RGB").save(dst, format="PNG")
            staged.append(fname)
    recipe["stagedUploadFilenames"] = staged

    if args.recipe_out:
        rp = Path(args.recipe_out)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
        recipe["recipeFile"] = str(rp)

    print(json.dumps(recipe, ensure_ascii=False, indent=2))


def cmd_ingest(args):
    src = Path(args.src)
    if not src.exists():
        raise FileNotFoundError(f"Downloaded image not found: {src}")

    recipe = {}
    if args.recipe:
        rp = Path(args.recipe)
        if rp.exists():
            recipe = json.loads(rp.read_text(encoding="utf-8"))

    face_id = args.face or recipe.get("faceId") or "xhsface0003"
    pose_id = args.pose or recipe.get("poseId") or "xhs_viral_P001_front"
    costume_id = args.costume or recipe.get("costumeId") or "WIN-0211"
    scene_id = args.scene or recipe.get("sceneId") or "auto"
    lighting_id = args.lighting or recipe.get("lightingId") or "raw_dappled_iphone"
    size = args.size or recipe.get("size") or "1024x1536"
    prompt = args.prompt or recipe.get("prompt") or ""

    out_dir = Path(args.out_dir) if args.out_dir else server.AI_OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    ts_sec = int(time.time())
    suffix_hex = uuid.uuid4().hex[:4]
    out_file = out_dir / f"Workbench_chatgpt-free_{costume_id}_{ts_sec}_{suffix_hex}.png"
    meta_file = out_file.with_suffix(".json")

    im = Image.open(src).convert("RGB")
    if not args.no_grain:
        im = server.apply_optical_realism(im, lighting_id)
    im.save(out_file, format="PNG")

    meta = {
        "faceId": face_id,
        "poseId": pose_id,
        "costumeId": costume_id,
        "sceneId": scene_id,
        "lightingId": lighting_id,
        "size": f"{im.width}x{im.height}" if not size else size,
        "engine": "chatgpt-free-web",
        "grainApplied": not args.no_grain,
        "prompt": prompt,
        "createdAt": datetime.now().strftime("%m-%d %H:%M"),
    }
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "ok": True,
                "imagePath": str(out_file),
                "metaPath": str(meta_file),
                "width": im.width,
                "height": im.height,
                "bytes": out_file.stat().st_size,
                "engine": "chatgpt-free-web",
                "grainApplied": not args.no_grain,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def main():
    parser = argparse.ArgumentParser(description="Su Zhiyi Workbench ChatGPT Free Web helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="Stage 3 reference PNGs and build workbench prompt")
    p_prep.add_argument("--face", required=True, help="Portrait ID, e.g. xhsface0003")
    p_prep.add_argument("--pose", default="auto", help="Pose ID or 'auto'")
    p_prep.add_argument("--costume", required=True, help="Costume ID, e.g. XHS-0010")
    p_prep.add_argument("--scene", default="auto", help="Scene ID or 'auto'")
    p_prep.add_argument("--lighting", default="auto", help="Lighting ID or 'auto'")
    p_prep.add_argument("--size", default="1024x1536", help="1024x1536 | 1024x1024 | 1536x1024")
    p_prep.add_argument("--use-depth", action="store_true", help="Use pose depth map instead of clay mannequin")
    p_prep.add_argument("--custom-prompt", default="", help="Optional prompt override")
    p_prep.add_argument("--uploads-dir", default="", help="Browser sandbox uploads directory")
    p_prep.add_argument("--recipe-out", default="", help="Optional path to save resolved recipe JSON")
    p_prep.set_defaults(func=cmd_prepare)

    p_ing = sub.add_parser("ingest", help="Ingest downloaded ChatGPT Free PNG into workbench AI gallery")
    p_ing.add_argument("--src", required=True, help="Path to downloaded image")
    p_ing.add_argument("--recipe", default="", help="Path to recipe JSON from prepare")
    p_ing.add_argument("--face", default="")
    p_ing.add_argument("--pose", default="")
    p_ing.add_argument("--costume", default="")
    p_ing.add_argument("--scene", default="")
    p_ing.add_argument("--lighting", default="")
    p_ing.add_argument("--size", default="")
    p_ing.add_argument("--prompt", default="")
    p_ing.add_argument("--out-dir", default="", help="Override output dir (default: AI_OUTPUT_DIR)")
    p_ing.add_argument("--no-grain", action="store_true", help="Skip apply_optical_realism grain")
    p_ing.set_defaults(func=cmd_ingest)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
