"""阿里云百炼 HTTP 传输层公共能力。

该模块只负责百炼业务空间端点、鉴权头、Data URL 校验/脱敏与音色定制
接口的请求，不包含任何模型能力或参数规则；具体模型适配器应通过继承
``BailianClientMixin`` 复用这些基础能力。
"""

import base64
import binascii
import re
from typing import Any

import httpx

from .utils import http


SPEECH_SYNTHESIZER_ENDPOINT = (
    "https://{workspace_id}.cn-beijing.maas.aliyuncs.com"
    "/api/v1/services/audio/tts/SpeechSynthesizer"
)
CUSTOMIZATION_ENDPOINT = (
    "https://{workspace_id}.cn-beijing.maas.aliyuncs.com"
    "/api/v1/services/audio/tts/customization"
)

_CLONE_DATA_URL_MIME_TYPES = frozenset({"audio/wav", "audio/mpeg", "audio/mp4"})
MAX_CLONE_AUDIO_BYTES = 10 * 1024 * 1024
_DATA_URL_RE = re.compile(
    r"data:audio/[A-Za-z0-9.+-]+;base64,[A-Za-z0-9+/=_-]+",
    re.IGNORECASE,
)


def redact_data_urls(value: Any) -> Any:
    """递归脱敏错误响应中的音频 Data URL，避免 Base64 泄漏到日志或前端。"""
    if isinstance(value, str):
        return _DATA_URL_RE.sub("<Data URL omitted>", value)
    if isinstance(value, dict):
        return {key: redact_data_urls(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_data_urls(item) for item in value]
    return value


def validate_clone_data_url(
    value: str, max_bytes: int = MAX_CLONE_AUDIO_BYTES
) -> tuple[str, int]:
    """校验百炼复刻音频 Data URL，并返回 MIME 与解码后字节数。"""
    if not isinstance(value, str) or not value.startswith("data:"):
        raise ValueError("audio_data_url 必须是 Base64 Data URL")

    header, separator, encoded = value.partition(",")
    if not separator or not encoded or not header.endswith(";base64"):
        raise ValueError("audio_data_url 格式错误，应为 data:{mime};base64,{data}")

    mime_type = header[5:-7].lower()
    if mime_type not in _CLONE_DATA_URL_MIME_TYPES:
        supported = ", ".join(sorted(_CLONE_DATA_URL_MIME_TYPES))
        raise ValueError(f"不支持的复刻音频 MIME 类型: {mime_type}，仅支持 {supported}")

    try:
        audio_bytes = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("audio_data_url 包含无效的 Base64 数据") from exc

    if not audio_bytes:
        raise ValueError("audio_data_url 不得包含空音频")
    if len(audio_bytes) > max_bytes:
        raise ValueError("复刻音频不得超过 10MB")

    return mime_type, len(audio_bytes)


class BailianClientMixin:
    """百炼工作空间 HTTP 客户端能力。

    子类需可访问 ``self.entry``、``self.template_key``。
    """

    _API_ENDPOINT = SPEECH_SYNTHESIZER_ENDPOINT
    _CUSTOMIZATION_ENDPOINT = CUSTOMIZATION_ENDPOINT

    def _bailian_endpoint(self, workspace_id: str, endpoint: str | None = None) -> str:
        template = endpoint or self._API_ENDPOINT
        return template.format(workspace_id=workspace_id)

    def _bailian_customization_url(self, workspace_id: str | None = None) -> str:
        workspace_id = (
            workspace_id
            if workspace_id is not None
            else self.entry.get("workspace_id", "")
        )
        return self._bailian_endpoint(workspace_id, self._CUSTOMIZATION_ENDPOINT)

    @staticmethod
    def _bailian_headers(api_key: str) -> dict[str, str]:
        return http.bearer_headers(api_key)

    async def _post_customization(
        self,
        payload: dict[str, Any],
        *,
        timeout: float = 30,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        """向百炼音色定制接口发送请求并返回 JSON。

        非 200 响应统一提取错误信息并脱敏 Data URL，抛出 RuntimeError。
        """
        url = self._bailian_customization_url(workspace_id)
        headers = self._bailian_headers(self.entry.get("api_key", ""))
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code != 200:
                try:
                    error_msg = http.extract_error_message(
                        resp.json(), fallback_text=resp.text
                    )
                except Exception:
                    error_msg = resp.text
                raise RuntimeError(
                    f"百炼 API 错误 (HTTP {resp.status_code}): "
                    f"{redact_data_urls(error_msg)}"
                )
            return resp.json()
