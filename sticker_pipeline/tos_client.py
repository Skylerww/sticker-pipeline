"""TOS upload helpers for turning local images into shareable object URLs."""

from __future__ import annotations

import mimetypes
import posixpath
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit
from urllib import error as url_error
from urllib import request as url_request

from .config import ensure_env_loaded, get_env, get_env_bool, get_env_int, get_required_env

ensure_env_loaded()

try:
    import tos
    from tos.exceptions import TosClientError as _SDKTosClientError
    from tos.exceptions import TosServerError as _SDKTosServerError
except ModuleNotFoundError:
    tos = None
    _SDKTosClientError = RuntimeError
    _SDKTosServerError = RuntimeError

DEFAULT_TOS_PREFIX = "reference-images"
DEFAULT_SIGNED_URL_EXPIRES = 3600


class TOSUploadError(RuntimeError):
    """Raised when TOS upload or URL generation fails."""


@dataclass(frozen=True)
class TOSUploadConfig:
    access_key: str
    secret_key: str
    endpoint: str
    region: str
    bucket: str
    security_token: str | None = None
    prefix: str = DEFAULT_TOS_PREFIX
    public_base_url: str | None = None
    object_acl: str | None = None
    return_signed_url: bool = False
    signed_url_expires: int = DEFAULT_SIGNED_URL_EXPIRES


def _require_tos_sdk() -> None:
    if tos is None:
        raise ModuleNotFoundError(
            "Missing `tos` dependency. Run `python3 -m pip install -e .` or `python3 -m pip install tos` first."
        )


def _normalize_endpoint(endpoint: str) -> str:
    cleaned = endpoint.strip()
    if "://" not in cleaned:
        cleaned = f"https://{cleaned}"
    return cleaned.rstrip("/")


def _normalize_prefix(prefix: str | None) -> str:
    if not prefix:
        return DEFAULT_TOS_PREFIX
    parts = [part for part in prefix.strip().split("/") if part]
    return "/".join(parts)


def _normalize_object_key(object_key: str) -> str:
    parts = [part for part in object_key.strip().split("/") if part]
    if not parts:
        raise ValueError("TOS object key cannot be empty.")
    return "/".join(parts)


def _sanitize_filename(filename: str) -> str:
    raw_name = Path(filename).name or "image"
    suffix = Path(raw_name).suffix.lower()
    stem = Path(raw_name).stem or "image"
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-._") or "image"
    return f"{safe_stem}{suffix}"


def _guess_content_type(filename: str, *, fallback: str = "application/octet-stream") -> str:
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or fallback


def _derive_filename_from_url(source_url: str, *, fallback: str) -> str:
    path = urlsplit(source_url).path
    candidate = Path(path).name
    return candidate or fallback


def _download_url(source_url: str, *, timeout: float = 120.0) -> tuple[bytes, str | None]:
    try:
        with url_request.urlopen(source_url, timeout=timeout) as response:
            content_type = response.headers.get_content_type()
            return response.read(), content_type
    except (url_error.URLError, url_error.HTTPError) as exc:
        raise TOSUploadError(f"Failed to download remote asset from `{source_url}`: {exc}") from exc


def _resolve_acl(acl_value: str | None) -> Any:
    if not acl_value:
        return None

    _require_tos_sdk()
    normalized = acl_value.strip()
    for acl_type in tos.ACLType:
        if normalized.lower() in {acl_type.value.lower(), acl_type.name.lower()}:
            return acl_type

    allowed = ", ".join(acl.value for acl in tos.ACLType if acl.value != "Unknown")
    raise ValueError(f"Unsupported TOS ACL `{acl_value}`. Supported values: {allowed}.")


def _build_default_object_key(prefix: str, filename: str) -> str:
    safe_name = _sanitize_filename(filename)
    now = datetime.now(timezone.utc)
    date_part = now.strftime("%Y%m%d")
    timestamp = now.strftime("%Y%m%dT%H%M%SZ")
    key_name = f"{timestamp}-{safe_name}"
    return posixpath.join(prefix, date_part, key_name) if prefix else posixpath.join(date_part, key_name)


def load_tos_upload_config() -> TOSUploadConfig:
    return TOSUploadConfig(
        access_key=get_required_env(
            "VOLCENGINE_TOS_ACCESS_KEY",
            "TOS_ACCESS_KEY",
            "TOS_AK",
            error_message="Missing TOS access key. Put VOLCENGINE_TOS_ACCESS_KEY in .env.",
        ),
        secret_key=get_required_env(
            "VOLCENGINE_TOS_SECRET_KEY",
            "TOS_SECRET_KEY",
            "TOS_SK",
            error_message="Missing TOS secret key. Put VOLCENGINE_TOS_SECRET_KEY in .env.",
        ),
        endpoint=_normalize_endpoint(
            get_required_env(
                "VOLCENGINE_TOS_ENDPOINT",
                "TOS_ENDPOINT",
                error_message="Missing TOS endpoint. Put VOLCENGINE_TOS_ENDPOINT in .env.",
            )
        ),
        region=get_required_env(
            "VOLCENGINE_TOS_REGION",
            "TOS_REGION",
            error_message="Missing TOS region. Put VOLCENGINE_TOS_REGION in .env.",
        ),
        bucket=get_required_env(
            "VOLCENGINE_TOS_BUCKET",
            "TOS_BUCKET",
            error_message="Missing TOS bucket. Put VOLCENGINE_TOS_BUCKET in .env.",
        ),
        security_token=get_env("VOLCENGINE_TOS_SECURITY_TOKEN", "TOS_SECURITY_TOKEN"),
        prefix=_normalize_prefix(get_env("VOLCENGINE_TOS_PREFIX", "TOS_PREFIX", default=DEFAULT_TOS_PREFIX)),
        public_base_url=get_env("VOLCENGINE_TOS_PUBLIC_BASE_URL", "TOS_PUBLIC_BASE_URL"),
        object_acl=get_env("VOLCENGINE_TOS_OBJECT_ACL", "TOS_OBJECT_ACL"),
        return_signed_url=get_env_bool("VOLCENGINE_TOS_RETURN_SIGNED_URL", "TOS_RETURN_SIGNED_URL", default=False),
        signed_url_expires=get_env_int(
            "VOLCENGINE_TOS_SIGNED_URL_EXPIRES",
            "TOS_SIGNED_URL_EXPIRES",
            default=DEFAULT_SIGNED_URL_EXPIRES,
        )
        or DEFAULT_SIGNED_URL_EXPIRES,
    )


class TOSUploader:
    """Upload local content to TOS and return an externally consumable URL."""

    def __init__(self, config: TOSUploadConfig | None = None) -> None:
        _require_tos_sdk()
        self.config = config or load_tos_upload_config()
        self._object_acl = _resolve_acl(self.config.object_acl)
        self.client = tos.TosClientV2(
            ak=self.config.access_key,
            sk=self.config.secret_key,
            endpoint=self.config.endpoint,
            region=self.config.region,
            security_token=self.config.security_token,
        )

    def build_download_url(
        self,
        object_key: str,
        *,
        signed: bool | None = None,
        expires: int | None = None,
    ) -> str:
        key = _normalize_object_key(object_key)
        use_signed = self.config.return_signed_url if signed is None else signed
        if use_signed:
            output = self.client.pre_signed_url(
                tos.HttpMethodType.Http_Method_Get,
                self.config.bucket,
                key,
                expires=expires or self.config.signed_url_expires,
            )
            return output.signed_url

        encoded_key = quote(key, safe="/-_.~")
        if self.config.public_base_url:
            return f"{self.config.public_base_url.rstrip('/')}/{encoded_key}"

        parsed = urlsplit(self.config.endpoint)
        scheme = parsed.scheme or "https"
        host = parsed.netloc or parsed.path
        return urlunsplit((scheme, f"{self.config.bucket}.{host}", f"/{encoded_key}", "", ""))

    def upload_file(
        self,
        file_path: str | Path,
        *,
        object_key: str | None = None,
        prefix: str | None = None,
        content_type: str | None = None,
        meta: dict[str, str] | None = None,
        return_signed_url: bool | None = None,
    ) -> dict[str, Any]:
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"Reference image not found: {path}")

        resolved_prefix = _normalize_prefix(prefix) if prefix else self.config.prefix
        key = _normalize_object_key(object_key) if object_key else _build_default_object_key(resolved_prefix, path.name)
        resolved_content_type = content_type or _guess_content_type(path.name)
        request_kwargs: dict[str, Any] = {"content_type": resolved_content_type}
        if self._object_acl is not None:
            request_kwargs["acl"] = self._object_acl
        if meta:
            request_kwargs["meta"] = {str(name): str(value) for name, value in meta.items()}

        try:
            output = self.client.put_object_from_file(
                self.config.bucket,
                key,
                str(path),
                **request_kwargs,
            )
        except (_SDKTosClientError, _SDKTosServerError) as exc:
            raise TOSUploadError(f"TOS upload failed for `{path.name}`: {exc}") from exc

        return {
            "bucket": self.config.bucket,
            "key": key,
            "url": self.build_download_url(key, signed=return_signed_url),
            "contentType": resolved_content_type,
            "size": path.stat().st_size,
            "etag": getattr(output, "etag", None),
            "versionId": getattr(output, "version_id", None),
            "sourceFile": str(path.resolve()),
        }

    def upload_bytes(
        self,
        content: bytes,
        *,
        file_name: str,
        object_key: str | None = None,
        prefix: str | None = None,
        content_type: str | None = None,
        meta: dict[str, str] | None = None,
        return_signed_url: bool | None = None,
    ) -> dict[str, Any]:
        resolved_prefix = _normalize_prefix(prefix) if prefix else self.config.prefix
        key = _normalize_object_key(object_key) if object_key else _build_default_object_key(resolved_prefix, file_name)
        resolved_content_type = content_type or _guess_content_type(file_name)
        request_kwargs: dict[str, Any] = {
            "content": content,
            "content_type": resolved_content_type,
        }
        if self._object_acl is not None:
            request_kwargs["acl"] = self._object_acl
        if meta:
            request_kwargs["meta"] = {str(name): str(value) for name, value in meta.items()}

        try:
            output = self.client.put_object(
                self.config.bucket,
                key,
                **request_kwargs,
            )
        except (_SDKTosClientError, _SDKTosServerError) as exc:
            raise TOSUploadError(f"TOS upload failed for `{file_name}`: {exc}") from exc

        return {
            "bucket": self.config.bucket,
            "key": key,
            "url": self.build_download_url(key, signed=return_signed_url),
            "contentType": resolved_content_type,
            "size": len(content),
            "etag": getattr(output, "etag", None),
            "versionId": getattr(output, "version_id", None),
            "sourceFile": None,
        }

    def upload_remote_file(
        self,
        source_url: str,
        *,
        file_name: str | None = None,
        object_key: str | None = None,
        prefix: str | None = None,
        content_type: str | None = None,
        meta: dict[str, str] | None = None,
        return_signed_url: bool | None = None,
    ) -> dict[str, Any]:
        resolved_file_name = file_name or _derive_filename_from_url(source_url, fallback="asset.bin")
        content, downloaded_content_type = _download_url(source_url)
        upload_result = self.upload_bytes(
            content,
            file_name=resolved_file_name,
            object_key=object_key,
            prefix=prefix,
            content_type=content_type or downloaded_content_type,
            meta=meta,
            return_signed_url=return_signed_url,
        )
        return {
            **upload_result,
            "originUrl": source_url,
        }


def upload_image_to_tos(
    file_path: str | Path,
    *,
    object_key: str | None = None,
    prefix: str | None = None,
    content_type: str | None = None,
    return_signed_url: bool | None = None,
) -> dict[str, Any]:
    return TOSUploader().upload_file(
        file_path,
        object_key=object_key,
        prefix=prefix,
        content_type=content_type,
        return_signed_url=return_signed_url,
    )
