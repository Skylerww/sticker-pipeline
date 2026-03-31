"""Ark API clients for prompt reasoning, image generation, and video generation."""

from __future__ import annotations

import json
from typing import Any
from urllib import error, request

from .config import ensure_env_loaded, get_env, get_env_bool, get_env_int

ensure_env_loaded()

ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
DEFAULT_MODEL = get_env("STICKER_GENERATION_MODEL", default="doubao-seed-2-0-lite-260215") or "doubao-seed-2-0-lite-260215"
DEFAULT_IMAGE_MODEL = get_env("STICKER_IMAGE_MODEL", default="doubao-seedream-4-5-251128") or "doubao-seedream-4-5-251128"
DEFAULT_VIDEO_MODEL = get_env("STICKER_VIDEO_MODEL", default="doubao-seedance-1-5-pro-251215") or "doubao-seedance-1-5-pro-251215"
DEFAULT_IMAGE_SIZE = get_env("STICKER_IMAGE_SIZE", default="2K") or "2K"
DEFAULT_IMAGE_COUNT = get_env_int("STICKER_IMAGE_COUNT", default=4) or 4
DEFAULT_VIDEO_COUNT = get_env_int("STICKER_VIDEO_COUNT", default=1) or 1
DEFAULT_VIDEO_DURATION = get_env_int("STICKER_VIDEO_DURATION", default=5) or 5
DEFAULT_VIDEO_POLL_INTERVAL = get_env_int("STICKER_VIDEO_POLL_INTERVAL", default=5) or 5
DEFAULT_VIDEO_TIMEOUT = get_env_int("STICKER_VIDEO_TIMEOUT", default=600) or 600
DEFAULT_VIDEO_RATIO = get_env("STICKER_VIDEO_RATIO", default="1:1") or "1:1"
DEFAULT_VIDEO_RESOLUTION = get_env("STICKER_VIDEO_RESOLUTION", default="480p") or "480p"
DEFAULT_GENERATE_VIDEO = get_env_bool("STICKER_GENERATE_VIDEO", default=True)


class ArkAPIError(RuntimeError):
    """Raised when Ark returns a failed HTTP response or unusable payload."""


class ArkVideoTaskError(RuntimeError):
    """Raised when a video generation task fails or times out."""


class ArkBaseClient:
    """Common Ark HTTP request logic shared by text, image, and video clients."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = ARK_BASE_URL,
        timeout: float = 60.0,
    ) -> None:
        ensure_env_loaded()
        resolved_api_key = api_key or get_env("VOLCENGINE_ARK_API_KEY", "ARK_API_KEY")
        if not resolved_api_key:
            raise ValueError(
                "Missing Ark API key. Put VOLCENGINE_ARK_API_KEY in .env or pass api_key explicitly."
            )

        self.api_key = resolved_api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request_json(
        self,
        path: str,
        *,
        method: str = "GET",
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        response_request = request.Request(
            url=f"{self.base_url}{path}",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method=method,
        )

        try:
            with request.urlopen(response_request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ArkAPIError(f"Ark API request failed: HTTP {exc.code} - {detail}") from exc
        except error.URLError as exc:
            raise ArkAPIError(f"Ark API request failed: {exc.reason}") from exc


class ArkResponsesClient(ArkBaseClient):
    """Client for the Responses API, used here to build sticker concepts and prompts."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = ARK_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = 60.0,
    ) -> None:
        super().__init__(api_key, base_url=base_url, timeout=timeout)
        self.model = model

    def create_response(
        self,
        input_items: list[dict[str, Any]],
        *,
        model: str | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model or self.model,
            "input": input_items,
        }
        if extra_body:
            body.update(extra_body)
        return self._request_json("/responses", method="POST", body=body)


class ArkMediaClient(ArkBaseClient):
    """Client for Ark image generation and asynchronous video generation APIs."""

    def generate_images(
        self,
        *,
        prompt: str,
        model: str = DEFAULT_IMAGE_MODEL,
        image: str | list[str] | None = None,
        response_format: str = "url",
        size: str = DEFAULT_IMAGE_SIZE,
        sequential_image_generation: str | None = None,
        max_images: int | None = None,
        watermark: bool = False,
        output_format: str | None = None,
        guidance_scale: float | None = None,
        seed: int | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "image": image,
            "response_format": response_format,
            "size": size,
            "watermark": watermark,
            "output_format": output_format,
            "guidance_scale": guidance_scale,
            "seed": seed,
            "sequential_image_generation": sequential_image_generation,
        }
        if max_images is not None:
            body["sequential_image_generation_options"] = {"max_images": max_images}
        if extra_body:
            body.update(extra_body)
        return self._request_json("/images/generations", method="POST", body=body)

    def create_video_task(
        self,
        *,
        prompt: str,
        image_url: str | None = None,
        model: str = DEFAULT_VIDEO_MODEL,
        duration: int = DEFAULT_VIDEO_DURATION,
        ratio: str = DEFAULT_VIDEO_RATIO,
        resolution: str = DEFAULT_VIDEO_RESOLUTION,
        return_last_frame: bool = True,
        generate_audio: bool = False,
        watermark: bool = False,
        seed: int | None = None,
        camera_fixed: bool | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        if image_url:
            content.append(
                {
                    "type": "image_url",
                    "role": "first_frame",
                    "image_url": {"url": image_url},
                }
            )

        body: dict[str, Any] = {
            "model": model,
            "content": content,
            "duration": duration,
            "ratio": ratio,
            "resolution": resolution,
            "return_last_frame": return_last_frame,
            "generate_audio": generate_audio,
            "watermark": watermark,
            "seed": seed,
            "camera_fixed": camera_fixed,
        }
        if extra_body:
            body.update(extra_body)
        return self._request_json("/contents/generations/tasks", method="POST", body=body)

    def get_video_task(self, task_id: str) -> dict[str, Any]:
        return self._request_json(f"/contents/generations/tasks/{task_id}")

    def wait_for_video_task(
        self,
        task_id: str,
        *,
        poll_interval_seconds: int = DEFAULT_VIDEO_POLL_INTERVAL,
        timeout_seconds: int = DEFAULT_VIDEO_TIMEOUT,
    ) -> dict[str, Any]:
        import time

        deadline = time.monotonic() + timeout_seconds
        while True:
            task = self.get_video_task(task_id)
            status = str(task.get("status") or "").lower()
            if status == "succeeded":
                return task
            if status in {"failed", "cancelled"}:
                raise ArkVideoTaskError(
                    f"Video generation task `{task_id}` failed with status `{status}`: {json.dumps(task, ensure_ascii=False)}"
                )
            if time.monotonic() >= deadline:
                raise ArkVideoTaskError(
                    f"Timed out waiting for video generation task `{task_id}` after {timeout_seconds} seconds."
                )
            time.sleep(max(1, poll_interval_seconds))


def extract_output_text(response_body: dict[str, Any]) -> str:
    chunks: list[str] = []
    for item in response_body.get("output", []):
        for content in item.get("content", []):
            if content.get("type") == "output_text" and content.get("text"):
                chunks.append(str(content["text"]))
    return "\n".join(chunks).strip()
