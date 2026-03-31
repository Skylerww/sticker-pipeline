"""Sticker generation orchestration for prompt planning, image generation, and video generation."""

from __future__ import annotations

import base64
import json
import posixpath
import re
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
    DEFAULT_VIDEO_POLL_INTERVAL,
    DEFAULT_VIDEO_RATIO,
    DEFAULT_VIDEO_RESOLUTION,
    DEFAULT_VIDEO_TIMEOUT,
    ArkMediaClient,
    ArkResponsesClient,
    extract_output_text,
)
from .build_sticker_prompt import build_sticker_prompt
from .config import get_env
from .prompt_loader import load_prompt_template
from .tos_client import TOSUploader, upload_image_to_tos

DEFAULT_REFERENCE_PREFIX = get_env("STICKER_REFERENCE_TOS_PREFIX", default="reference-images") or "reference-images"
DEFAULT_OUTPUT_IMAGE_PREFIX = get_env("STICKER_OUTPUT_IMAGE_TOS_PREFIX", default="sticker-images") or "sticker-images"
DEFAULT_OUTPUT_VIDEO_PREFIX = get_env("STICKER_OUTPUT_VIDEO_TOS_PREFIX", default="sticker-videos") or "sticker-videos"


def _sanitize_text_block(text: str) -> str:
    return text.strip()


def _build_model_user_text(pipeline: dict[str, Any], extra_instructions: str | None = None) -> str:
    normalized = pipeline["normalized"]
    payload = {
        "renderKey": pipeline["renderKey"],
        "normalized": normalized,
        "localPrompt": pipeline["prompt"],
    }
    extra_requirements = [
        "- 透明背景，单角色表情包，主体清晰，避免复杂前景和背景。",
        "- 保持 OpenClaw 小龙虾玻璃球 AI 宠物设定，Q 版，轮廓清楚，可爱表情包风格。",
        "- 文案必须短，适合聊天窗口展示。",
        "- render_prompt 使用英文，negative_prompt 使用英文，video_prompt 使用英文。",
        "- video_prompt 要适合图生视频：动作小而明确，适合 5 秒左右的循环或短视频演绎。",
    ]
    if extra_instructions:
        extra_requirements.extend(["- 补充要求：", _sanitize_text_block(extra_instructions)])

    template = load_prompt_template("sticker_generation_request.txt")
    return template.replace(
        "{{PAYLOAD_JSON}}",
        json.dumps(payload, ensure_ascii=False, indent=2),
    ).replace(
        "{{EXTRA_REQUIREMENTS_BLOCK}}",
        "\n".join(extra_requirements),
    )


def _resolve_reference_image(
    *,
    reference_image_url: str | None = None,
    reference_image_path: str | None = None,
    reference_image_key: str | None = None,
    reference_image_prefix: str = DEFAULT_REFERENCE_PREFIX,
) -> tuple[str | None, dict[str, Any] | None]:
    if reference_image_url and reference_image_path:
        raise ValueError("Pass either reference_image_url or reference_image_path, not both.")

    if reference_image_path:
        upload_result = upload_image_to_tos(
            reference_image_path,
            object_key=reference_image_key,
            prefix=reference_image_prefix,
        )
        return upload_result["url"], {
            "source": "tos",
            **upload_result,
        }

    if reference_image_url:
        return reference_image_url, {
            "source": "url",
            "url": reference_image_url,
        }

    return None, None


def build_sticker_generation_request(
    input_data: dict[str, Any] | None = None,
    *,
    reference_image_url: str | None = None,
    reference_image_path: str | None = None,
    reference_image_key: str | None = None,
    reference_image_prefix: str = DEFAULT_REFERENCE_PREFIX,
    extra_instructions: str | None = None,
    model: str = DEFAULT_MODEL,
) -> dict[str, Any]:
    pipeline = build_sticker_prompt(input_data)
    resolved_reference_image_url, reference_image = _resolve_reference_image(
        reference_image_url=reference_image_url,
        reference_image_path=reference_image_path,
        reference_image_key=reference_image_key,
        reference_image_prefix=reference_image_prefix,
    )
    content: list[dict[str, Any]] = []
    if resolved_reference_image_url:
        content.append({"type": "input_image", "image_url": resolved_reference_image_url})
    content.append(
        {
            "type": "input_text",
            "text": _build_model_user_text(pipeline, extra_instructions),
        }
    )

    return {
        "pipeline": pipeline,
        "referenceImage": reference_image,
        "requestBody": {
            "model": model,
            "input": [
                {
                    "role": "user",
                    "content": content,
                }
            ],
        },
    }


def _extract_json_block(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        return None

    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _fallback_concept(pipeline: dict[str, Any], model_output_text: str) -> dict[str, Any]:
    normalized = pipeline["normalized"]
    caption = normalized["caption"]
    return {
        "caption": caption,
        "expression": normalized["emotionState"],
        "pose": normalized["behaviorState"],
        "composition": "transparent background, centered subject, readable at small sticker sizes",
        "scene_tags": normalized["sceneTags"],
        "visual_hints": normalized["visualHints"],
        "render_prompt": pipeline["prompt"],
        "negative_prompt": "complex background, multiple characters, tiny subject, unreadable text, blur",
        "video_prompt": (
            f"Cute sticker-style short animation of the same character with subtle motion, blinking, and expressive movement. "
            f"Keep the caption feeling as '{caption}', maintain the same composition and character identity."
        ),
        "raw_text": model_output_text,
    }


def _derive_image_prompt(concept: dict[str, Any]) -> str:
    caption = concept.get("caption")
    render_prompt = str(concept.get("render_prompt") or "").strip()
    if caption and caption not in render_prompt:
        return f"{render_prompt}\nSticker caption: {caption}."
    return render_prompt


def _derive_video_prompt(concept: dict[str, Any]) -> str:
    prompt = str(concept.get("video_prompt") or "").strip()
    if prompt:
        return prompt

    render_prompt = str(concept.get("render_prompt") or "").strip()
    return (
        f"{render_prompt}. Short cute sticker animation, subtle body movement, blinking eyes, "
        "slight bounce, keep the character centered and recognizable."
    )


def _upload_generated_image(
    image_item: dict[str, Any],
    *,
    tos_uploader: TOSUploader,
    output_prefix: str,
    sequence_index: int,
) -> dict[str, Any]:
    if image_item.get("url"):
        remote_url = str(image_item["url"])
        file_name = f"sticker-{sequence_index:02d}.png"
        upload_result = tos_uploader.upload_remote_file(
            remote_url,
            file_name=file_name,
            prefix=output_prefix,
        )
        return {
            "sequence": sequence_index,
            "modelUrl": remote_url,
            "modelSize": image_item.get("size"),
            "tos": upload_result,
        }

    if image_item.get("b64_json"):
        image_bytes = base64.b64decode(str(image_item["b64_json"]))
        upload_result = tos_uploader.upload_bytes(
            image_bytes,
            file_name=f"sticker-{sequence_index:02d}.png",
            prefix=output_prefix,
            content_type="image/png",
        )
        return {
            "sequence": sequence_index,
            "modelUrl": None,
            "modelSize": image_item.get("size"),
            "tos": upload_result,
        }

    raise ValueError(f"Ark image response item is missing both url and b64_json: {image_item}")


def _build_video_last_frame_prefix(output_prefix: str) -> str:
    return posixpath.join(output_prefix, "last-frames")


def _assert_image_generation_succeeded(image_response: dict[str, Any]) -> None:
    if image_response.get("data"):
        return

    error_body = image_response.get("error")
    if error_body:
        raise RuntimeError(f"Ark image generation failed: {json.dumps(error_body, ensure_ascii=False)}")

    raise RuntimeError(f"Ark image generation returned no images: {json.dumps(image_response, ensure_ascii=False)}")


class StickerGenerator:
    def __init__(self, client: ArkResponsesClient | None = None) -> None:
        self.client = client or ArkResponsesClient()

    def generate(
        self,
        input_data: dict[str, Any] | None = None,
        *,
        reference_image_url: str | None = None,
        reference_image_path: str | None = None,
        reference_image_key: str | None = None,
        reference_image_prefix: str = DEFAULT_REFERENCE_PREFIX,
        extra_instructions: str | None = None,
        model: str = DEFAULT_MODEL,
        extra_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        request_payload = build_sticker_generation_request(
            input_data,
            reference_image_url=reference_image_url,
            reference_image_path=reference_image_path,
            reference_image_key=reference_image_key,
            reference_image_prefix=reference_image_prefix,
            extra_instructions=extra_instructions,
            model=model,
        )
        response_body = self.client.create_response(
            request_payload["requestBody"]["input"],
            model=model,
            extra_body=extra_body,
        )
        output_text = extract_output_text(response_body)
        concept = _extract_json_block(output_text) or _fallback_concept(request_payload["pipeline"], output_text)
        return {
            **request_payload["pipeline"],
            "model": model,
            "referenceImage": request_payload.get("referenceImage"),
            "requestBody": request_payload["requestBody"],
            "modelOutputText": output_text,
            "concept": concept,
            "response": response_body,
        }


def generate_sticker_concept(
    input_data: dict[str, Any] | None = None,
    *,
    api_key: str | None = None,
    reference_image_url: str | None = None,
    reference_image_path: str | None = None,
    reference_image_key: str | None = None,
    reference_image_prefix: str = DEFAULT_REFERENCE_PREFIX,
    extra_instructions: str | None = None,
    model: str = DEFAULT_MODEL,
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    generator = StickerGenerator(ArkResponsesClient(api_key=api_key, model=model))
    return generator.generate(
        input_data,
        reference_image_url=reference_image_url,
        reference_image_path=reference_image_path,
        reference_image_key=reference_image_key,
        reference_image_prefix=reference_image_prefix,
        extra_instructions=extra_instructions,
        model=model,
        extra_body=extra_body,
    )


def generate_sticker_assets(
    input_data: dict[str, Any] | None = None,
    *,
    api_key: str | None = None,
    reference_image_url: str | None = None,
    reference_image_path: str | None = None,
    reference_image_key: str | None = None,
    reference_image_prefix: str = DEFAULT_REFERENCE_PREFIX,
    extra_instructions: str | None = None,
    concept_model: str = DEFAULT_MODEL,
    image_model: str = DEFAULT_IMAGE_MODEL,
    video_model: str = DEFAULT_VIDEO_MODEL,
    sticker_count: int = DEFAULT_IMAGE_COUNT,
    generate_video: bool = DEFAULT_GENERATE_VIDEO,
    video_count: int = DEFAULT_VIDEO_COUNT,
    image_size: str = DEFAULT_IMAGE_SIZE,
    image_output_prefix: str = DEFAULT_OUTPUT_IMAGE_PREFIX,
    video_output_prefix: str = DEFAULT_OUTPUT_VIDEO_PREFIX,
    video_duration: int = DEFAULT_VIDEO_DURATION,
    video_ratio: str = DEFAULT_VIDEO_RATIO,
    video_resolution: str = DEFAULT_VIDEO_RESOLUTION,
    video_poll_interval_seconds: int = DEFAULT_VIDEO_POLL_INTERVAL,
    video_timeout_seconds: int = DEFAULT_VIDEO_TIMEOUT,
    concept_extra_body: dict[str, Any] | None = None,
    image_extra_body: dict[str, Any] | None = None,
    video_extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    concept_result = generate_sticker_concept(
        input_data,
        api_key=api_key,
        reference_image_url=reference_image_url,
        reference_image_path=reference_image_path,
        reference_image_key=reference_image_key,
        reference_image_prefix=reference_image_prefix,
        extra_instructions=extra_instructions,
        model=concept_model,
        extra_body=concept_extra_body,
    )
    concept = concept_result["concept"]
    reference_image = concept_result.get("referenceImage")
    media_client = ArkMediaClient(api_key=api_key)
    tos_uploader = TOSUploader()

    sequential_mode = "auto" if sticker_count > 1 else "disabled"
    image_response = media_client.generate_images(
        prompt=_derive_image_prompt(concept),
        model=image_model,
        image=reference_image["url"] if reference_image else None,
        size=image_size,
        sequential_image_generation=sequential_mode,
        max_images=sticker_count,
        extra_body=image_extra_body,
    )
    _assert_image_generation_succeeded(image_response)

    sticker_images: list[dict[str, Any]] = []
    for index, image_item in enumerate(image_response.get("data") or [], start=1):
        sticker_images.append(
            _upload_generated_image(
                image_item,
                tos_uploader=tos_uploader,
                output_prefix=image_output_prefix,
                sequence_index=index,
            )
        )

    sticker_videos: list[dict[str, Any]] = []
    if generate_video and sticker_images:
        for image_entry in sticker_images[: max(0, video_count)]:
            video_task = media_client.create_video_task(
                prompt=_derive_video_prompt(concept),
                image_url=image_entry["tos"]["url"],
                model=video_model,
                duration=video_duration,
                ratio=video_ratio,
                resolution=video_resolution,
                extra_body=video_extra_body,
            )
            task_id = str(video_task["id"])
            final_task = media_client.wait_for_video_task(
                task_id,
                poll_interval_seconds=video_poll_interval_seconds,
                timeout_seconds=video_timeout_seconds,
            )
            content = final_task.get("content") or {}
            video_url = content.get("video_url")
            if not video_url:
                raise ValueError(f"Ark video task `{task_id}` succeeded but did not return `content.video_url`.")

            uploaded_video = tos_uploader.upload_remote_file(
                str(video_url),
                file_name=f"sticker-video-{image_entry['sequence']:02d}.mp4",
                prefix=video_output_prefix,
                content_type="video/mp4",
            )
            last_frame_upload = None
            if content.get("last_frame_url"):
                last_frame_upload = tos_uploader.upload_remote_file(
                    str(content["last_frame_url"]),
                    file_name=f"sticker-video-{image_entry['sequence']:02d}-last-frame.png",
                    prefix=_build_video_last_frame_prefix(video_output_prefix),
                    content_type="image/png",
                )

            sticker_videos.append(
                {
                    "sequence": image_entry["sequence"],
                    "taskId": task_id,
                    "status": final_task.get("status"),
                    "sourceImage": image_entry["tos"]["url"],
                    "modelVideoUrl": video_url,
                    "modelLastFrameUrl": content.get("last_frame_url"),
                    "tosVideo": uploaded_video,
                    "tosLastFrame": last_frame_upload,
                    "task": final_task,
                }
            )

    return {
        **concept_result,
        "assetPlan": {
            "conceptModel": concept_model,
            "imageModel": image_model,
            "videoModel": video_model if generate_video else None,
            "stickerCount": sticker_count,
            "videoCount": video_count if generate_video else 0,
            "imageSize": image_size,
            "videoDuration": video_duration if generate_video else None,
            "videoRatio": video_ratio if generate_video else None,
            "videoResolution": video_resolution if generate_video else None,
        },
        "imageGenerationResponse": image_response,
        "stickerImages": sticker_images,
        "stickerVideos": sticker_videos,
    }
