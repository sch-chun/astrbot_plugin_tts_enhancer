"""Fish Audio Text-to-Speech 公共适配器。"""

import re
from typing import Any

import httpx

from astrbot.api import logger

from .base import TTSProviderAdapter
from .utils.audio import save_audio_bytes
from .utils.http import bearer_headers, extract_error_message

API_URL = "https://api.fish.audio/v1/tts"
S2_MODELS = ("s2.1-pro", "s2-pro")
MIN_SPEED = 0.5
MAX_SPEED = 2.0
LATENCIES = ("low", "normal", "balanced")
# 官方 TTSRequest.language：maxLength 35，pattern ^[A-Za-z0-9_-]*$（空串等同留空）。
# 越界会 400，而 call_api 对 400 只记日志返回空串，用户侧只会看到「没声音」，故本地先拦。
LANGUAGE_RE = re.compile(r"[A-Za-z0-9_-]{0,35}")

# 免费档（当前仅 S3 的 s3-pro-free）：官方 ProsodyControl 说明免费开发者模型只支持
# 默认 speed=1.0 / volume=0.0，传入自定义值会返回 400。免费档不得暴露/下发这两个字段。
FREE_MODELS = frozenset({"s3-pro-free"})
BASE_FIELDS = frozenset({"language"})
PROSODY_FIELDS = frozenset({"speed", "volume"})

# 能力说明书档位块：<!-- tier:paid -->...<!-- /tier:paid --> /
# <!-- tier:free -->...<!-- /tier:free -->；渲染时仅保留当前档位块并去掉标记。
_TIER_BLOCK_RE = re.compile(
    r"<!--\s*tier:(?P<tier>paid|free)\s*-->\n?(?P<body>.*?)<!--\s*/tier:(?P=tier)\s*-->\n?",
    re.DOTALL,
)


def render_tier_blocks(text: str, *, free: bool) -> str:
    """按档位渲染说明书中的 tier 标记块（保留当前档位正文、删除另一档位与标记）。"""
    keep = "free" if free else "paid"

    def _replace(match: re.Match[str]) -> str:
        return match.group("body") if match.group("tier") == keep else ""

    return _TIER_BLOCK_RE.sub(_replace, text)


class FishAudioAdapter(TTSProviderAdapter):
    SUPPORTED_MODELS = S2_MODELS
    DEFAULT_MODEL = "s2.1-pro"
    DEFAULT_LATENCY = "normal"
    # 子类可收窄可用的 latency；未列出的值回退默认，避免发送官方未承诺的参数。
    ALLOWED_LATENCIES = LATENCIES
    # 已下线模型 → 下线原因（用于日志）。命中时直接失败，避免静默回退到付费模型。
    RETIRED_MODELS: dict[str, str] = {}
    MODEL_NAME = ""
    SUPPORTS_LOUDNESS_NORMALIZATION = True
    # S3 由服务端固定采样、自动分块，不发送对应字段；S2 / Drama 3 保持原行为。
    SEND_SAMPLING_PARAMS = True
    SEND_CHUNKING_PARAMS = True
    TOOL_EXTRA_FIELDS = BASE_FIELDS | PROSODY_FIELDS

    # ———————— 档位判定与说明书渲染 ————————

    def _effective_model(self, config: dict[str, Any] | None = None) -> str:
        """返回实际生效的模型名（不记日志；未知值按 _resolve_model 语义回退默认）。

        固定 ``MODEL_NAME`` 的适配器直接返回该值；否则取 config 中 ``model``
        （缺省 ``DEFAULT_MODEL``）去空白，在 ``SUPPORTED_MODELS`` 中原样返回，
        其余未知值回退 ``DEFAULT_MODEL``（S3 默认即 s3-pro-free，免费档）。
        """
        if self.MODEL_NAME:
            return self.MODEL_NAME
        cfg = self.entry if config is None else config
        model = str(cfg.get("model") or self.DEFAULT_MODEL).strip()
        if model in self.SUPPORTED_MODELS:
            return model
        return self.DEFAULT_MODEL

    def is_free_tier(self, config: dict[str, Any] | None = None) -> bool:
        """当前配置是否命中免费档模型（按实际生效模型判定）。"""
        return self._effective_model(config) in FREE_MODELS

    def tool_extra_fields(self) -> frozenset[str]:
        """免费档不暴露 speed/volume（官方免费模型不支持自定义 prosody）。"""
        if self.is_free_tier():
            return BASE_FIELDS
        return BASE_FIELDS | PROSODY_FIELDS

    def _load_docs(self) -> str:
        """按当前档位渲染能力说明书中的 tier 标记块。"""
        raw = super()._load_docs()
        return render_tier_blocks(raw, free=self.is_free_tier())

    # ————————————————————————

    def _resolve_model(self, config: dict[str, Any]) -> str:
        if self.MODEL_NAME:
            return self.MODEL_NAME
        model = str(config.get("model") or self.DEFAULT_MODEL).strip()
        retired_reason = self.RETIRED_MODELS.get(model)
        if retired_reason is not None:
            logger.error(
                f"模型 {model} 已下线（{retired_reason}）。"
                f"请改选 {self.DEFAULT_MODEL}，或改用替代供应商。"
            )
            return ""
        if model not in self.SUPPORTED_MODELS:
            logger.warning(f"不支持的模型 {model}，将使用 {self.DEFAULT_MODEL}")
        return self._effective_model(config)

    def _resolve_latency(self, config: dict[str, Any]) -> str:
        latency = str(config.get("latency") or self.DEFAULT_LATENCY).strip().lower()
        if latency not in self.ALLOWED_LATENCIES:
            logger.warning(f"不支持的 latency {latency}，将使用 {self.DEFAULT_LATENCY}")
            latency = self.DEFAULT_LATENCY
        return latency

    def validate_params(self, params: dict) -> tuple[bool, str]:
        if self.is_free_tier():
            unsupported = [
                key
                for key in ("speed", "volume")
                if key in params and params[key] is not None
            ]
            if unsupported:
                return (
                    False,
                    f"免费模型（{self._effective_model()}）不支持 "
                    f"{'、'.join(unsupported)} 参数",
                )
        if "speed" in params and params["speed"] is not None:
            speed = self._as_float(params["speed"])
            if speed is None or not (MIN_SPEED <= speed <= MAX_SPEED):
                return False, f"speed 必须在 {MIN_SPEED}~{MAX_SPEED} 之间"
        if "volume" in params and params["volume"] is not None:
            if self._as_float(params["volume"]) is None:
                return False, "volume 必须是数字"
        if "language" in params and params["language"] is not None:
            language = params["language"]
            if not isinstance(language, str):
                return False, "language 必须是字符串"
            if not LANGUAGE_RE.fullmatch(language.strip()):
                return (
                    False,
                    "language 必须是 ≤35 位的 BCP-47 标签（仅字母、数字、- 或 _）",
                )
        return True, ""

    def sanitize_params(self, params: dict) -> dict:
        out: dict[str, Any] = {"text": params.get("text", "")}
        if self.is_free_tier():
            dropped = [
                key for key in ("speed", "volume") if params.get(key) is not None
            ]
            if dropped:
                logger.warning(
                    f"免费模型 {self._effective_model()} 不支持 "
                    f"{'、'.join(dropped)}，已忽略"
                )
        else:
            speed = self._as_float(params.get("speed"))
            if speed is not None and MIN_SPEED <= speed <= MAX_SPEED:
                out["speed"] = speed
            volume = self._as_float(params.get("volume"))
            if volume is not None:
                out["volume"] = volume
        language = params.get("language")
        if isinstance(language, str):
            lang = language.strip()
            if lang and LANGUAGE_RE.fullmatch(lang):
                out["language"] = lang
        return out

    def _http_kwargs(self, timeout: int) -> dict:
        kwargs: dict[str, Any] = {"timeout": timeout}
        proxy = self.entry.get("proxy")
        if isinstance(proxy, str) and proxy.strip():
            kwargs["proxy"] = proxy.strip()
        return kwargs

    def _resolve_reference_id(
        self, voice_id: str | None, config: dict[str, Any]
    ) -> str | None:
        return voice_id or config.get("reference_id") or None

    async def call_api(
        self,
        text: str,
        raw_params: dict[str, Any],
        config: dict[str, Any],
        voice_id: str | None = None,
    ) -> str:
        api_key = config.get("api_key")
        if not api_key:
            logger.error("Fish Audio API Key 未配置")
            return ""

        model = self._resolve_model(config)
        if not model:
            return ""

        final_text = raw_params.get("text") or text
        if not final_text:
            logger.error("TTS 文本为空")
            return ""

        fmt = config.get("format", "mp3")
        if fmt not in ("mp3", "wav", "pcm", "opus"):
            logger.warning(f"不支持的格式 {fmt}，回退到 mp3")
            fmt = "mp3"

        payload: dict[str, Any] = {
            "text": final_text,
            "format": fmt,
            "latency": self._resolve_latency(config),
            "normalize": bool(config.get("normalize", True)),
        }

        reference_id = self._resolve_reference_id(voice_id, config)
        if reference_id:
            payload["reference_id"] = reference_id

        if fmt == "mp3":
            bitrate = self._as_int(config.get("mp3_bitrate", 128))
            payload["mp3_bitrate"] = bitrate if bitrate in (64, 128, 192) else 128
        elif fmt in ("wav", "pcm"):
            sample_rate = self._as_int(config.get("sample_rate", 44100))
            payload["sample_rate"] = sample_rate if sample_rate is not None else 44100
        elif fmt == "opus":
            bitrate = self._as_int(config.get("opus_bitrate", -1000))
            payload["opus_bitrate"] = bitrate if bitrate is not None else -1000

        language = raw_params.get("language")
        if language and isinstance(language, str) and language.strip():
            payload["language"] = language.strip()

        prosody: dict[str, Any] = {}
        if self.is_free_tier(config):
            dropped = [
                key for key in ("speed", "volume") if raw_params.get(key) is not None
            ]
            if dropped:
                logger.warning(f"免费模型 {model} 不支持 {'、'.join(dropped)}，已忽略")
        else:
            speed = self._as_float(raw_params.get("speed"))
            if speed is not None and MIN_SPEED <= speed <= MAX_SPEED:
                prosody["speed"] = speed
            volume = self._as_float(raw_params.get("volume"))
            if volume is not None:
                prosody["volume"] = volume
        normalize_loudness = config.get("normalize_loudness", True)
        if self.SUPPORTS_LOUDNESS_NORMALIZATION and isinstance(
            normalize_loudness, bool
        ):
            prosody["normalize_loudness"] = normalize_loudness
        if prosody:
            payload["prosody"] = prosody

        if self.SEND_SAMPLING_PARAMS:
            for key in (
                "temperature",
                "top_p",
                "repetition_penalty",
                "early_stop_threshold",
            ):
                value = self._as_float(config.get(key))
                if value is not None:
                    payload[key] = value
        if self.SEND_CHUNKING_PARAMS:
            for key in ("chunk_length", "min_chunk_length", "max_new_tokens"):
                value = self._as_int(config.get(key))
                if value is not None:
                    payload[key] = value
            condition_on_previous_chunks = config.get(
                "condition_on_previous_chunks", True
            )
            if isinstance(condition_on_previous_chunks, bool):
                payload["condition_on_previous_chunks"] = condition_on_previous_chunks

        features = config.get("features", "")
        if isinstance(features, str) and features.strip():
            payload["features"] = [
                item.strip() for item in features.split(",") if item.strip()
            ]

        if config.get("use_pronunciation_dictionary"):
            dictionary_id = config.get("pronunciation_dictionary_id")
            dictionary_version = config.get("pronunciation_dictionary_version")
            if dictionary_id and dictionary_version:
                payload["pronunciation_dictionary"] = [
                    {"id": dictionary_id, "version": dictionary_version}
                ]
            else:
                logger.warning("已启用发音词典但未提供完整 id/version，将忽略该参数")

        headers = bearer_headers(api_key)
        headers["model"] = model
        timeout = self._as_int(config.get("timeout", 120)) or 120

        try:
            async with httpx.AsyncClient(**self._http_kwargs(timeout)) as client:
                response = await client.post(API_URL, headers=headers, json=payload)
                response.raise_for_status()
                content = response.content
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            try:
                error = extract_error_message(exc.response.json(), exc.response.text)
            except Exception:
                error = exc.response.text or str(exc)
            logger.error(f"Fish Audio TTS 调用失败 ({status}): {error}")
            return ""
        except httpx.TimeoutException:
            logger.error(f"Fish Audio TTS 超时 (timeout={timeout}s)")
            return ""
        except Exception as exc:
            logger.error(f"Fish Audio TTS 调用失败: {exc}")
            return ""

        if not content:
            logger.error("Fish Audio 响应无音频数据")
            return ""

        return save_audio_bytes(config.get("_data_dir", ""), content, fmt)
