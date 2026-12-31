"""百炼 Qwen Audio 4 TTS 适配器"""

from typing import Any

from astrbot.api import logger

from ._bailian_speech_synthesizer import (
    MAX_INSTRUCTION_CHARS,
    BailianSpeechSynthesizerAdapter,
)


class BailianQwenAudio4TTSAdapter(BailianSpeechSynthesizerAdapter):
    """百炼 Qwen Audio 4 TTS 适配器。

    相对百炼 SpeechSynthesizer 公共基类的差异：
    - 固定单模型 ``qwen-audio-4-tts``，无 flash / plus 后缀；
    - 仅支持声音复刻，不支持声音设计；
    - 复刻不支持 language_hints / enable_preprocess / max_prompt_audio_length；
    - ``tts_enhance`` 新增 duration 字段，并支持配置 enable_llm_tn /
      speech_mode / speaker_prosody（复刻音色音色与韵律解耦）。
    """

    DISPLAY_NAME = "百炼 Qwen Audio 4 TTS"
    MODEL_NAME = "qwen-audio-4-tts"

    # 官方《Qwen-Audio-TTS 音色列表》qwen-audio-4-tts 语言、方言与口音完整代码表。
    VALID_LANGS = [
        "en",
        "zh",
        "zh-ha",
        "zh-qd",
        "zh-nj",
        "zh-tj",
        "zh-nan",
        "zh-yue",
        "zh-wz",
        "zh-hn",
        "zh-sc",
        "zh-sz",
        "zh-jn",
        "zh-shan",
        "zh-ne",
        "zh-yn",
        "zh-ah",
        "zh-cq",
        "zh-hz",
        "zh-sh",
        "zh-hb",
        "zh-jx",
        "zh-sx",
        "zh-he",
        "zh-gs",
        "zh-nx",
        "zh-cmn-tw",
        "zh-cmn-abc",
        "zh-cmn-hk",
        "zh-cmn-gx",
        "zh-yue-hk",
        "en-us",
        "en-gb",
        "es-mx",
        "hi",
        "ca",
        "nl",
        "he",
        "uk",
        "ka",
        "az",
        "si",
        "te",
        "ceb",
        "be",
        "my",
        "sq",
        "km",
        "iu",
        "ml",
        "af",
        "pt-br",
        "id",
        "fil",
        "kk",
        "pt",
        "sr",
        "ru",
        "tr",
        "mn",
        "ta",
        "la",
        "mg",
        "gn",
        "it",
        "hy",
        "ig",
        "mt",
        "crh",
        "min",
        "kg",
        "de",
        "ltg",
        "bug",
        "ht",
        "ilo",
        "pag",
        "ja",
        "ak",
        "ban",
        "es",
        "ny",
        "nso",
        "bem",
        "fuv",
        "ss",
        "kab",
        "bjn",
        "ki",
        "st",
        "sw",
        "dyu",
        "ace",
        "azj",
        "eu",
        "als",
        "uzn",
        "rw",
        "lus",
        "prs",
        "pes",
        "gl",
        "so",
        "arz",
        "sd",
        "fr",
        "ba",
        "am",
        "ckb",
        "azb",
        "pbt",
        "ar",
        "ky",
        "mai",
        "hne",
        "awa",
        "mag",
        "or",
        "ug",
        "ti",
        "gu",
        "kn",
        "bn",
        "pa",
        "ks",
        "as",
        "khk",
        "bho",
        "ne",
        "mni",
        "mr",
        "sn",
        "kok",
        "sat",
        "vi",
        "kam",
        "ko",
        "jv",
        "ha",
        "ln",
        "mi",
        "yo",
        "ast",
        "wo",
        "cy",
        "ms",
        "ur",
        "lg",
        "oc",
        "th",
        "tg",
        "dz",
        "lv",
        "sl",
        "is",
        "lt",
        "bg",
        "sk",
        "fi",
        "cs",
        "et",
        "hu",
        "sv",
        "bs",
        "no",
        "hr",
        "pl",
        "lb",
        "el",
        "da",
        "zu",
        "su",
        "ga",
        "mk",
        "lo",
        "fa",
        "ro",
        "crs",
    ]

    TOOL_EXTRA_FIELDS = BailianSpeechSynthesizerAdapter.TOOL_EXTRA_FIELDS | frozenset(
        {"duration"}
    )

    # 官方音色设计支持模型列表不含 qwen-audio-4-tts。
    SUPPORTS_VOICE_DESIGN = False
    # 复刻 HTTP API 适用模型说明未列 qwen-audio-4-tts，本期不发送这三项。
    SUPPORTS_CLONE_LANGUAGE_HINTS = False
    SUPPORTS_CLONE_PREPROCESS = False
    SUPPORTS_CLONE_MAX_PROMPT_AUDIO_LENGTH = False

    SPEECH_MODES = ("prosody", "similarity")
    DURATION_MAX = 60.0
    BIT_RATE_MIN = 6
    BIT_RATE_MAX = 510
    BIT_RATE_DEFAULT = 32

    def _extract_model_from_voice_id(self, voice_id: str) -> str | None:
        """Qwen Audio 4 为固定单模型，不解析 flash/plus 后缀。"""
        return None

    def _resolve_synthesis_model(self, config: dict[str, Any], voice: str) -> str:
        return self.MODEL_NAME

    def _resolve_target_model(self, params: dict) -> str:
        return self.MODEL_NAME

    def _instruction_tool_description(self) -> str:
        return (
            "自然语言指令，仅用于描述情感、语气、角色、表达风格等；"
            "不要在其中指定语种或方言（方言/口音请用 language_hints）。"
            f"总长度不超过 {MAX_INSTRUCTION_CHARS} 个字符（汉字按 2 个字符计，标点、字母、数字、"
            "假名、谚文等按 1 个字符计），超出会被服务端截断，请保持简洁。"
        )

    def _extra_tool_properties(self) -> dict[str, dict[str, Any]]:
        return {
            "duration": {
                "type": "number",
                "minimum": 0,
                "maximum": self.DURATION_MAX,
                "description": (
                    "目标音频时长（秒），范围 0-60；大于 0 时生效，0 或不传表示不指定。"
                    "建议仅用户明确要求时长或配音对时时使用，设为自然朗读时长的 "
                    "0.5~2 倍；同时设置 rate 时模型先按目标时长合成再调整语速。"
                ),
            }
        }

    def _validate_extra_params(self, params: dict) -> tuple[bool, str]:
        if "duration" in params and params["duration"] is not None:
            duration = self._as_float(params["duration"])
            if duration is None or not (0 <= duration <= self.DURATION_MAX):
                return (
                    False,
                    "duration 必须是 0-60 之间的数字（0 表示不指定）。"
                    f"当前值: {params['duration']}",
                )
        return True, ""

    def _sanitize_extra_params(self, params: dict, sanitized: dict[str, Any]) -> None:
        hints = sanitized.get("language_hints")
        if isinstance(hints, list) and len(hints) > 1:
            logger.warning(
                f"{self.template_key} language_hints 只有第一个元素生效，"
                f"已忽略其余值: {hints[1:]}"
            )
            sanitized["language_hints"] = hints[:1]
        if "duration" not in params or params["duration"] is None:
            return
        duration = self._as_float(params["duration"])
        if duration is None or not (0 <= duration <= self.DURATION_MAX):
            logger.warning(f"丢弃非法的 duration 参数: {params['duration']}")
            return
        if duration > 0:
            sanitized["duration"] = duration

    def _resolve_duration(
        self, raw_params: dict[str, Any], config: dict[str, Any]
    ) -> float | None:
        """工具参数优先，其次读取配置中的 duration；0 / 非法值忽略。"""
        raw_duration = raw_params.get("duration")
        if raw_duration is not None:
            parsed = self._as_float(raw_duration)
            if parsed is not None and 0 < parsed <= self.DURATION_MAX:
                return parsed
            if raw_duration not in (0, "0"):
                logger.warning(f"忽略非法的 duration 参数: {raw_duration}")

        cfg_duration = config.get("duration")
        if cfg_duration not in (None, "", 0, 0.0, "0"):
            parsed = self._as_float(cfg_duration)
            if parsed is not None and 0 < parsed <= self.DURATION_MAX:
                return parsed
            logger.warning(
                f"{self.template_key} 忽略非法的 duration 配置: {cfg_duration}"
            )
        return None

    def _add_bit_rate(
        self, input_payload: dict[str, Any], config: dict[str, Any]
    ) -> None:
        if input_payload.get("format") != "opus":
            return
        raw_rate = config.get("bit_rate", self.BIT_RATE_DEFAULT)
        rate = self._as_int(raw_rate)
        if rate is None or not (self.BIT_RATE_MIN <= rate <= self.BIT_RATE_MAX):
            logger.warning(
                f"{self.template_key} bit_rate={raw_rate!r} 不在 "
                f"{self.BIT_RATE_MIN}-{self.BIT_RATE_MAX}，回退到 "
                f"{self.BIT_RATE_DEFAULT}"
            )
            rate = self.BIT_RATE_DEFAULT
        input_payload["bit_rate"] = rate

    def _add_synthesis_extras(
        self,
        input_payload: dict[str, Any],
        raw_params: dict[str, Any],
        config: dict[str, Any],
        voice: str,
    ) -> None:
        duration = self._resolve_duration(raw_params, config)
        if duration is not None:
            input_payload["duration"] = duration

        self._add_bit_rate(input_payload, config)

        enable_llm_tn = self._as_bool(config.get("enable_llm_tn", True))
        if enable_llm_tn is None:
            enable_llm_tn = True
        if enable_llm_tn is False:
            input_payload["enable_llm_tn"] = False

        raw_mode = config.get("speech_mode", "prosody")
        mode = str(raw_mode or "prosody").strip().lower()
        if mode not in self.SPEECH_MODES:
            logger.warning(
                f"{self.template_key} speech_mode={raw_mode!r} 非法，回退 prosody"
            )
            mode = "prosody"

        # 官方文档：speaker_timbre / speaker_prosody 仅限复刻音色之间组合，
        # 不能与系统音色混用；similarity 与 speaker_prosody 同样仅限复刻音色。
        is_cloned_voice = voice.startswith(f"{self.MODEL_NAME}-")
        if mode == "similarity" and not is_cloned_voice:
            logger.warning(
                f"{self.template_key} speech_mode=similarity 仅适用于复刻音色，"
                "系统音色已回退 prosody"
            )
            mode = "prosody"

        speaker_timbre = str(config.get("speaker_timbre", "") or "").strip()
        if speaker_timbre and not is_cloned_voice:
            logger.warning(
                f"{self.template_key} speaker_timbre 仅适用于复刻音色，"
                "系统音色已忽略该配置"
            )
            speaker_timbre = ""

        speaker_prosody = str(config.get("speaker_prosody", "") or "").strip()
        if speaker_prosody:
            if mode != "similarity":
                logger.warning(
                    f"{self.template_key} 配置了 speaker_prosody 但 speech_mode 不是 "
                    "similarity，已忽略 speaker_prosody"
                )
            else:
                # 省略 speaker_timbre 时沿用 voice；与 speaker_prosody 联用时按官方示例显式写出。
                input_payload["speaker_timbre"] = speaker_timbre or voice
                input_payload["speaker_prosody"] = speaker_prosody
                input_payload["speech_mode"] = "similarity"
        elif mode == "similarity":
            if speaker_timbre:
                input_payload["speaker_timbre"] = speaker_timbre
            input_payload["speech_mode"] = "similarity"
        elif speaker_timbre:
            input_payload["speaker_timbre"] = speaker_timbre
