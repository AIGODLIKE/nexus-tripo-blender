# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Network boundary for the official Tripo API. Credentials only go to the API origin."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from hashlib import sha256
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import unquote, urlparse
from urllib.request import build_opener, HTTPRedirectHandler, Request


class ServiceError(ValueError):
    def __init__(self, message, *, status=0, retry_after=0):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SecureDownload(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def require_https(url):
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ServiceError("服务返回的文件地址无效。")
    return url


@dataclass(frozen=True)
class Connection:
    region: str
    secret: str = field(repr=False)


class Tripo:
    def __init__(self, key):
        if not key or not key.secret:
            raise ValueError("请先在本机配置 Tripo API 密钥。")
        self.base = {
            "global": "https://openapi.tripo3d.ai/v3",
            "cn": "https://openapi.tripo3d.com/v3",
        }[key.region]
        self.key = key.secret
        self.api = build_opener(NoRedirect)
        self.files = build_opener(SecureDownload)
        self.upload_objects = {}

    def request(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = Request(
            self.base + path,
            data,
            {"Content-Type": "application/json", "Authorization": "Bearer " + self.key},
        )
        try:
            with self.api.open(req, timeout=35) as response:
                obj = json.load(response)
        except HTTPError as exc:
            with exc:
                try:
                    error = json.loads(exc.read(65536))
                    detail = error.get("message", "") if isinstance(error, dict) else ""
                    if exc.code == 429 and isinstance(error, dict):
                        detail = (
                            "同类任务已满，请等待其中一个完成后再试。"
                            if error.get("code") == 2000
                            else "请求过于频繁，请稍后再试。"
                        )
                except (ValueError, TypeError):
                    detail = ""
                delay = exc.headers.get("Retry-After", "")
                raise ServiceError(
                    f"Tripo 请求失败（{exc.code}） {str(detail).replace(self.key, '•••')[:320]}",
                    status=exc.code,
                    retry_after=int(delay) if delay.isdigit() else 0,
                ) from None
        if (
            not isinstance(obj, dict)
            or obj.get("code") != 0
            or not isinstance(obj.get("data"), dict)
        ):
            message = obj.get("message") if isinstance(obj, dict) else None
            raise ServiceError(
                str(message or "Tripo 返回了无法识别的响应。").replace(
                    self.key, "•••"
                )[:320],
            )
        return obj["data"]

    def upload(self, path):
        path = Path(path)
        fmt = path.suffix[1:].lower()
        size = path.stat().st_size
        maximum = 20 if fmt in {"png", "jpeg", "jpg", "webp"} else 150
        if not 0 < size <= maximum * 1024 * 1024:
            raise ValueError(f"文件必须大于零且不超过 {maximum} MB。")
        ticket = self.request("/files/presign", {"format": fmt})
        with path.open("rb") as stream:
            req = Request(
                require_https(ticket["presigned_url"]),
                stream,
                method="PUT",
                headers={
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(size),
                },
            )
            with self.api.open(req, timeout=180):
                pass
        object_key = unquote(urlparse(ticket["presigned_url"]).path).lstrip("/")
        self.upload_objects[ticket["file_token"]] = sha256(
            object_key.encode()
        ).hexdigest()
        return ticket["file_token"]

    def download(self, url, path):
        path = Path(path)
        temp = None
        try:
            with self.files.open(require_https(url), timeout=75) as src:
                with NamedTemporaryFile(
                    dir=path.parent, prefix=".partial-", delete=False
                ) as dst:
                    temp = Path(dst.name)
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                size = temp.stat().st_size
                expected = src.headers.get("Content-Length")
                if not size or (expected and size != int(expected)):
                    raise ServiceError("下载文件不完整，请继续接收。")
            os.replace(temp, path)
        finally:
            if temp:
                temp.unlink(missing_ok=True)
