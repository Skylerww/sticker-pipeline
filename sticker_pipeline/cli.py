"""Command line entrypoints for concept generation, TOS upload, and full sticker asset rendering."""

from __future__ import annotations

import argparse
import json
from typing import Any

from .ark_client import (
    DEFAULT_GENERATE_VIDEO,
    DEFAULT_IMAGE_COUNT,
    DEFAULT_IMAGE_MODEL,
    DEFAULT_IMAGE_SIZE,
    DEFAULT_MODEL,
    DEFAULT_VIDEO_COUNT,
    DEFAULT_VIDEO_DURATION,
    DEFAULT_VIDEO_MODEL,
    DEFAULT_VIDEO_RATIO,
    DEFAULT_VIDEO_RESOLUTION,
)
from .generator import (
    build_sticker_generation_request,
    generate_sticker_assets,
    generate_sticker_concept,
)
from .tos_client import upload_image_to_tos


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build and render OpenClaw sticker assets with Ark + TOS.")
    parser.add_argument("--text", default="", help="Source text used to infer sticker intent.")
    parser.add_argument("--caption", default="", help="Explicit caption override.")
    parser.add_argument("--system-state", dest="system_state", default=None)
    parser.add_argument("--behavior-state", dest="behavior_state", default=None)
    parser.add_argument("--emotion-state", dest="emotion_state", default=None)
    parser.add_argument("--sticker-intent", dest="sticker_intent", default=None)
    parser.add_argument("--intensity", type=int, default=None)
    parser.add_argument("--style", default=None)
    parser.add_argument("--scene-tag", action="append", default=[])
    parser.add_argument("--visual-hint", action="append", default=[])
    parser.add_argument("--reference-image-url", default=None)
    parser.add_argument("--reference-image-path", default=None, help="Upload a local image to TOS and use the returned URL.")
    parser.add_argument("--reference-image-key", default=None, help="Optional custom TOS object key for the uploaded image.")
    parser.add_argument("--extra-instructions", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Concept/planning model. Defaults to doubao-seed-2-0-lite-260215.")
    parser.add_argument("--image-model", default=DEFAULT_IMAGE_MODEL)
    parser.add_argument("--video-model", default=DEFAULT_VIDEO_MODEL)
    parser.add_argument("--sticker-count", type=int, default=DEFAULT_IMAGE_COUNT)
    parser.add_argument("--video-count", type=int, default=DEFAULT_VIDEO_COUNT)
    parser.add_argument("--image-size", default=DEFAULT_IMAGE_SIZE)
    parser.add_argument("--video-duration", type=int, default=DEFAULT_VIDEO_DURATION)
    parser.add_argument("--video-ratio", default=DEFAULT_VIDEO_RATIO)
    parser.add_argument("--video-resolution", default=DEFAULT_VIDEO_RESOLUTION)
    parser.add_argument("--render-assets", action="store_true", help="Generate sticker image(s) and optional video, then upload results to TOS.")
    parser.add_argument("--no-video", action="store_true", help="Disable video generation when --render-assets is enabled.")
    parser.add_argument("--upload-only", action="store_true", help="Only upload --reference-image-path to TOS and print the result.")
    parser.add_argument("--dry-run", action="store_true", help="Only print the concept request payload without calling Ark.")
    return parser


def _build_input_data(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "sourceText": args.text,
        "caption": args.caption,
        "systemState": args.system_state,
        "behaviorState": args.behavior_state,
        "emotionState": args.emotion_state,
        "stickerIntent": args.sticker_intent,
        "intensity": args.intensity,
        "style": args.style,
        "sceneTags": args.scene_tag,
        "visualHints": args.visual_hint,
    }


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.reference_image_url and args.reference_image_path:
        parser.error("Use either --reference-image-url or --reference-image-path, not both.")
    if args.upload_only and not args.reference_image_path:
        parser.error("--upload-only requires --reference-image-path.")
    if args.upload_only and args.render_assets:
        parser.error("--upload-only cannot be combined with --render-assets.")
    if args.dry_run and args.render_assets:
        parser.error("--dry-run only supports concept request inspection, not --render-assets.")

    if args.upload_only:
        result = upload_image_to_tos(
            args.reference_image_path,
            object_key=args.reference_image_key,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    input_data = _build_input_data(args)

    if args.render_assets:
        result = generate_sticker_assets(
            input_data,
            api_key=args.api_key,
            reference_image_url=args.reference_image_url,
            reference_image_path=args.reference_image_path,
            reference_image_key=args.reference_image_key,
            extra_instructions=args.extra_instructions,
            concept_model=args.model,
            image_model=args.image_model,
            video_model=args.video_model,
            sticker_count=args.sticker_count,
            generate_video=DEFAULT_GENERATE_VIDEO and not args.no_video,
            video_count=args.video_count,
            image_size=args.image_size,
            video_duration=args.video_duration,
            video_ratio=args.video_ratio,
            video_resolution=args.video_resolution,
        )
    elif args.dry_run:
        result = build_sticker_generation_request(
            input_data,
            reference_image_url=args.reference_image_url,
            reference_image_path=args.reference_image_path,
            reference_image_key=args.reference_image_key,
            extra_instructions=args.extra_instructions,
            model=args.model,
        )
    else:
        result = generate_sticker_concept(
            input_data,
            api_key=args.api_key,
            reference_image_url=args.reference_image_url,
            reference_image_path=args.reference_image_path,
            reference_image_key=args.reference_image_key,
            extra_instructions=args.extra_instructions,
            model=args.model,
        )

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
