"""百炼 Speech Synthesizer 适配器"""

from pathlib import Path
import random
import traceback
import unicodedata

import httpx

from astrbot.api import logger
from astrbot.core.agent.tool import FunctionTool

from ._bailian_client import (
    MAX_CLONE_AUDIO_BYTES,
    BailianClientMixin,
    redact_data_urls,
    validate_clone_data_url,
)
from .base import TTSProviderAdapter
from .mixins import VoiceManageable
from .utils.audio import save_audio_bytes

from typing import Any, Optional


# 兼容旧测试/调用方：保留模块级常量与包装函数（测试会 monkeypatch 此常量）。
_MAX_CLONE_AUDIO_BYTES = MAX_CLONE_AUDIO_BYTES
_redact_data_urls = redact_data_urls


def _validate_clone_data_url(value: str) -> tuple[str, int]:
    return validate_clone_data_url(value, max_bytes=_MAX_CLONE_AUDIO_BYTES)


# 百炼 seed 合法区间（官方文档：0~65535 为固定种子，范围之外由服务端随机）。
SEED_MIN = 0
SEED_MAX = 65535

# 百炼非实时语音合成：input.instruction 上限 100 个字符，超出部分服务端会截断。
# 计数口径由本适配器覆写的 _count_text_chars 实现（汉字 2，其他 1），与基类默认的
# 东亚宽度规则不同：汉字（简体、繁体、日文汉字、韩文汉字）按 2 个字符计，其他字符
# （含全角标点、字母、数字、假名、谚文等）一律按 1 个计。
MAX_INSTRUCTION_CHARS = 100

# 复刻与声音设计音色创建后，百炼均会异步部署（DEPLOYING → OK）。状态查询交由
# 前端轮询 /voice/query（见 main.py），后端创建即返回初始状态，不阻塞等待部署。


class BailianSpeechSynthesizerAdapter(
    BailianClientMixin, TTSProviderAdapter, VoiceManageable
):
    """百炼 Speech Synthesizer 端点公共基类。

    负责百炼 SpeechSynthesizer 系列的公共能力：工具 schema、参数校验/清洗、
    百炼文本计数规则、语音合成请求与音色管理。各模型只需声明/覆写能力差异，
    不要在本类里追加模型专属的硬编码分支。

    Attributes:
        _API_ENDPOINT (str): 阿里云百炼 TTS API 的端点地址
        VALID_LANGS (list[str]): 支持的语言代码列表
        docs_content (str): 标准 TTS 参数使用文档内容
        design_docs_content (str): 声音设计音色专用文档内容
    """

    # 可被覆盖
    VALID_LANGS = [
        "zh",
        "en",
        "fr",
        "de",
        "ja",
        "ko",
        "ru",
        "pt",
        "th",
        "id",
        "vi",
        "es",
        "it",
        "ms",
        "fil",
        "ar",
    ]
    MODEL_NAME = ""
    TOOL_EXTRA_FIELDS = frozenset(
        {
            "enable_markdown_filter",
            "instruction",
            "language_hints",
            "pitch",
            "rate",
            "volume",
        }
    )

    # 模型是否支持 AIGC 隐性标识。CosyVoice v3.5 不在官方支持范围内，子类关闭。
    SUPPORTS_AIGC_TAG = True

    # 模型能力开关（子类按官方支持范围声明，默认保持现有百炼模型能力）。
    SUPPORTS_VOICE_DESIGN = True
    SUPPORTS_CLONE_LANGUAGE_HINTS = True
    SUPPORTS_CLONE_PREPROCESS = True
    SUPPORTS_CLONE_MAX_PROMPT_AUDIO_LENGTH = True

    # 百炼采样率白名单：Opus 仅支持其中五档，其余档位对 Opus 非法。
    SAMPLE_RATES = (8000, 12000, 16000, 22050, 24000, 44100, 48000)
    OPUS_SAMPLE_RATES = (8000, 12000, 16000, 24000, 48000)

    # 百炼 SpeechSynthesizer 公共 Opus 码率范围（kbps）与默认值。
    BIT_RATE_MIN = 6
    BIT_RATE_MAX = 510
    BIT_RATE_DEFAULT = 32

    def __init__(self, entry: dict) -> None:
        """初始化适配器，加载标准文档和（如支持）声音设计专用文档。

        Args:
            entry (dict): 供应商配置字典，包含 API 密钥、工作空间 ID 等信息
        """
        super().__init__(entry=entry)
        safe_entry = dict(entry)
        api_key = safe_entry.get("api_key", "")
        if len(api_key) > 5:
            safe_entry["api_key"] = "*****" + api_key[-5:]
        else:
            safe_entry["api_key"] = "*****"

        logger.debug(
            f"Initializing {self.__class__.__name__} with entry: {safe_entry}, MODEL_NAME: {self.MODEL_NAME}"
        )
        self.docs_content = self._load_docs()
        self.design_docs_content = (
            self._load_design_docs() if self.SUPPORTS_VOICE_DESIGN else ""
        )

        # 配置一致性检查：voice 解析出的 model 与显式配置的 model 是否冲突
        voice = entry.get("voice", "")
        config_model = entry.get("model")
        parsed_model = self._extract_model_from_voice_id(voice)
        if parsed_model is not None and config_model and config_model != parsed_model:
            logger.warning(
                f"[{self.template_key}] 配置中的 model='{config_model}' 与音色 ID 解析出的 "
                f"model='{parsed_model}' 不一致，合成时将使用解析值。请检查配置。"
            )

    # ———————— 文本计数（覆写基类） ————————

    @staticmethod
    def _is_han_char(ch: str) -> bool:
        """判断字符是否属于百炼计数口径中的「汉字」。

        涵盖 CJK 统一表意文字及其扩展区、兼容表意文字（即简体、繁体、日文汉字、
        韩文汉字）；``々``（U+3005）与 ``〇``（U+3007）按汉字保守计 2，避免低估。
        """
        if ch in ("\u3005", "\u3007"):
            return True
        name = unicodedata.name(ch, "")
        return "CJK UNIFIED IDEOGRAPH" in name or "CJK COMPATIBILITY IDEOGRAPH" in name

    def _count_text_chars(self, text: str) -> int:
        """覆写基类默认的东亚宽度规则：百炼口径汉字 2、其他字符（含全角标点、
        假名、谚文等）一律 1。

        基类 ``validate_text_length``（如声音设计 ``voice_prompt`` 上限 500）也随之
        使用本规则，与前端 ``useTextValidator.countChars`` 的「汉字按 2 字符计算」
        提示口径一致。
        """
        if not text:
            return 0
        return sum(2 if self._is_han_char(ch) else 1 for ch in text)

    def _truncate_instruction(self, text: str) -> str:
        """按百炼加权规则保留不超过 MAX_INSTRUCTION_CHARS 的最长前缀。"""
        if self._count_text_chars(text) <= MAX_INSTRUCTION_CHARS:
            return text
        used = 0
        kept: list[str] = []
        for ch in text:
            weight = 2 if self._is_han_char(ch) else 1
            if used + weight > MAX_INSTRUCTION_CHARS:
                break
            kept.append(ch)
            used += weight
        return "".join(kept)

    # ———————— 语音合成 ————————

    def _load_design_docs(self) -> str:
        """加载声音设计音色专用文档。

        Returns:
            str: 声音设计专用文档的文本内容，如果文件不存在则返回空字符串
        """
        docs_path = Path(__file__).parent / "docs" / f"{self.template_key}_design.md"
        if docs_path.exists():
            return docs_path.read_text(encoding="utf-8")
        logger.warning(f"{self.template_key} design docs not found at {docs_path}")
        return ""

    def get_docs_for_voice(self, voice: str) -> str:
        """根据音色 ID 返回对应的文档。

        仅支持声音设计的模型会按音色 ID 区分标准文档与设计音色文档；
        不支持设计的模型（如 Qwen Audio 4 TTS）恒返回标准文档。

        Args:
            voice (str): 音色 ID，如果为空则返回标准文档

        Returns:
            str: 对应音色类型的参数使用文档内容
        """
        if not voice:
            logger.warning("voice_id is empty, using standard docs")
            return self.docs_content

        if not self.SUPPORTS_VOICE_DESIGN:
            return self.docs_content

        parts = voice.split("-")
        name_parts = self.MODEL_NAME.split("-")
        if len(parts) == len(name_parts) + 4 and parts[len(name_parts) + 1] == "vd":
            return self.design_docs_content

        return self.docs_content

    # ---------- 1. 定义工具 Schema ----------
    def _instruction_tool_description(self) -> str:
        return (
            "自然语言指令，用于描述语种、方言、情感、语速等表现。"
            f"总长度不超过 {MAX_INSTRUCTION_CHARS} 个字符"
            "（汉字按 2 个字符计，标点、字母、数字、假名、谚文等"
            "按 1 个字符计），超出会被服务端截断，请保持简洁。"
        )

    def _extra_tool_properties(self) -> dict[str, dict[str, Any]]:
        """子类可返回模型专属的额外工具参数 schema。"""
        return {}

    def get_tool_schema(self) -> FunctionTool:
        """返回用于 TTS 参数增强的 Function Tool。"""
        properties: dict[str, dict[str, Any]] = {
            "text": {"type": "string", "description": "需要合成的文本。"},
            "instruction": {
                "type": "string",
                "description": self._instruction_tool_description(),
            },
            "volume": {
                "type": "integer",
                "minimum": 0,
                "maximum": 100,
                "description": "音量，范围 0-100，默认 50。",
            },
            "rate": {
                "type": "number",
                "minimum": 0.5,
                "maximum": 2.0,
                "description": "语速倍率，范围 0.5-2.0，默认 1.0。",
            },
            "pitch": {
                "type": "number",
                "minimum": 0.5,
                "maximum": 2.0,
                "description": "音调倍率，范围 0.5-2.0，默认 1.0。",
            },
            "language_hints": {
                "type": "array",
                "items": {"type": "string", "enum": self.VALID_LANGS},
                "description": "指定语音合成的目标语言，建议与文本语种一致；每次只传一个语言/方言/口音代码。",
            },
            "enable_markdown_filter": {
                "type": "boolean",
                "description": (
                    "是否启用 Markdown 过滤。当待合成文本包含表格、链接、"
                    "标题等 Markdown 结构时设为 true，服务会在合成前将其"
                    "转换为适合朗读的文本；普通文本无需开启。默认 false。"
                ),
            },
        }
        properties.update(self._extra_tool_properties())
        return self.build_enhance_tool(
            "为语音合成提供增强参数，包括文本、指令、音量、语速和语言提示。",
            {
                "type": "object",
                "properties": properties,
                "required": ["text"],
            },
        )

    # ---------- 2. 构建 SubAgent 系统提示 ----------
    def get_subagent_system_prompt(self) -> str:
        """构建 SubAgent 的系统提示，用于指导参数优化。

        该方法生成一个系统提示，指导 SubAgent 如何根据待合成文本优化语音合成参数。
        提示中包含了 TTS 模型的参数使用说明和具体的优化要求。

        Returns:
            str: 包含参数优化指导的系统提示文本
        """
        voice = self.entry.get("voice", "")
        docs = self.get_docs_for_voice(voice)
        return f"""你是语音合成参数优化助手，负责为 {self.MODEL_NAME} 模型准备合成参数。以下是 {self.MODEL_NAME} 模型的参数使用说明：

{docs}

现在请根据用户提供的文本和上下文，调用 `tts_enhance` 工具，提供合适的参数（包括 text 和其他可选参数）。请直接调用工具，不要额外解释。"""

    def _resolve_sample_rate(self, config: dict[str, Any]) -> int:
        """解析采样率，非法档位回退到 24000。

        采样率统一取自 ``sample_rate``。Opus 仅支持 8000/12000/16000/24000/48000，
        若用户为 Opus 选了其他档位（例如配置页仍显示全档位），后端自动回退到 24000，
        避免把非法组合发给百炼 API。
        """
        fmt = config.get("format", "wav")
        allowed = self.OPUS_SAMPLE_RATES if fmt == "opus" else self.SAMPLE_RATES
        raw = config.get("sample_rate", 24000)

        rate = self._as_int(raw)
        if rate not in allowed:
            logger.warning(
                f"{self.template_key} sample_rate={raw} 在 format={fmt} 下不受支持，回退到 24000"
            )
            return 24000
        return rate

    def _add_bit_rate(
        self, input_payload: dict[str, Any], config: dict[str, Any]
    ) -> None:
        """Opus 格式下写入 bit_rate（kbps）；非法值回退默认 32。"""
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

    def _resolve_seed(self, raw: Any) -> int:
        """把配置里的 seed 归一为合法值（0~65535）。

        统一语义（与「百炼音频生成」一致，与 Eleven 不同）：

        - ``0``~``65535``（含字符串数字）→ 原样下发，固定种子；
        - ``-1`` / 缺键 / 越界 / 非法值 → **本地随机**一个 0~65535 的值。

        此前 ``seed == -1`` 时不下发该字段，服务端会退化为固定默认种子，
        导致同一文本每次生成结果完全相同；改为本地随机后，配置页「-1 每次随机」
        的说明才真正成立。
        """
        seed = self._as_int(raw)
        if seed is not None and SEED_MIN <= seed <= SEED_MAX:
            return seed
        if raw not in (None, -1, "-1"):
            logger.warning(
                f"{self.template_key} seed={raw!r} 不在 {SEED_MIN}-{SEED_MAX}，已改为本地随机"
            )
        return random.randint(SEED_MIN, SEED_MAX)

    # ---------- 3. 调用 TTS API ----------
    def _resolve_synthesis_model(self, config: dict[str, Any], voice: str) -> str:
        """解析合成请求使用的模型名。

        默认按百炼 ``flash`` / ``plus`` 后缀拼装；单模型模型（如 Qwen4）可覆写。
        """
        parsed_model = self._extract_model_from_voice_id(voice)
        if parsed_model is not None:
            model_suffix = parsed_model
        else:
            model_suffix = config.get("model")
            if model_suffix not in ("flash", "plus"):
                logger.warning("无法确定 model 参数，将使用默认模型 'flash'")
                model_suffix = "flash"
        return f"{self.MODEL_NAME}-{model_suffix}"

    def _resolve_target_model(self, params: dict) -> str:
        """解析音色创建时使用的 target_model。"""
        model = params.get("model") or self.entry.get("model", "flash")
        return f"{self.MODEL_NAME}-{model}"

    def _add_synthesis_extras(
        self,
        input_payload: dict[str, Any],
        raw_params: dict[str, Any],
        config: dict[str, Any],
        voice: str,
    ) -> None:
        """子类可向合成 ``input`` 写入模型专属字段。"""
        return None

    async def call_api(
        self,
        text: str,  # 原始文本（备用）
        raw_params: dict[str, Any],  # 从工具解析出的参数（优先）
        config: dict[str, Any],  # 当前供应商的 entry 配置
        voice_id: Optional[str] = None,
    ) -> str:
        """执行 TTS 合成，调用阿里云百炼 API 并返回音频文件路径。

        该方法是 TTS 合成的核心方法，负责：
        1. 提取和合并配置参数
        2. 构造 API 请求 payload
        3. 调用阿里云百炼 TTS API
        4. 下载生成的音频文件

        Args:
            text (str): 原始待合成文本，作为备用参数
            raw_params (dict[str, Any]): 从工具解析出的参数，优先级高于 text
            config (dict[str, Any]): 当前供应商的配置信息，包含 API 密钥等

        Returns:
            str: 生成的音频文件路径，失败时返回空字符串
        """

        # 提取配置
        api_key = config.get("api_key", "")
        workspace_id = config.get("workspace_id", "")

        # 确定使用的 voice
        voice = voice_id or config.get("voice")
        if not voice:
            raise ValueError("未提供音色 ID，无法合成语音")

        model = self._resolve_synthesis_model(config, voice)

        timeout = config.get("timeout", 60)
        format_type = config.get("format", "wav")
        sample_rate = self._resolve_sample_rate(config)

        # AIGC 隐性标识仅 wav/mp3/opus 支持；pcm 及不支持的模型（CosyVoice v3.5）
        # 即使旧配置残留开关也不传，避免把非法组合发给 API。
        enable_aigc = (
            self.SUPPORTS_AIGC_TAG
            and format_type in ("wav", "mp3", "opus")
            and self._as_bool(config.get("enable_aigc_tag", False)) is True
        )
        aigc_propagator = config.get("aigc_propagator", "")
        aigc_propagate_id = config.get("aigc_propagate_id", "")

        # ---------- 合并参数（工具参数优先） ----------
        # text: 优先使用 raw_params 中的，否则使用传入的 text
        final_text = raw_params.get("text", text)
        if not final_text:
            logger.error("TTS 文本为空")
            return ""

        # 其他参数：如果 raw_params 中有则使用，否则不传（让 API 使用默认值）
        final_instruction = raw_params.get("instruction")
        final_volume = raw_params.get("volume")
        final_rate = raw_params.get("rate")
        final_pitch = raw_params.get("pitch")
        final_language_hints = raw_params.get("language_hints")
        final_markdown_filter = (
            self._as_bool(raw_params["enable_markdown_filter"])
            if "enable_markdown_filter" in raw_params
            else None
        )

        # 构造 payload
        payload = {
            "model": model,
            "input": {
                "text": final_text,
                "voice": voice,
                "format": format_type,
                "sample_rate": sample_rate,
            },
        }

        # 可选参数（仅当存在时添加）
        if isinstance(final_instruction, str):
            final_instruction = final_instruction.strip()
        if final_instruction and isinstance(final_instruction, str):
            clamped = self._truncate_instruction(final_instruction)
            if clamped != final_instruction:
                logger.warning(
                    f"{self.template_key} instruction 超出百炼上限 "
                    f"{MAX_INSTRUCTION_CHARS} 字符（汉字按 2 计，当前 "
                    f"{self._count_text_chars(final_instruction)}），已截断"
                )
            payload["input"]["instruction"] = clamped
        if final_volume is not None:
            payload["input"]["volume"] = final_volume
        if final_rate is not None:
            payload["input"]["rate"] = final_rate
        if final_pitch is not None:
            payload["input"]["pitch"] = final_pitch
        if final_language_hints:
            payload["input"]["language_hints"] = final_language_hints
        if final_markdown_filter is not None:
            payload["input"]["enable_markdown_filter"] = final_markdown_filter

        # 配置中的固定参数：seed 始终下发（-1 / 缺键 / 越界 → 本地随机）。
        payload["input"]["seed"] = self._resolve_seed(config.get("seed", -1))
        if enable_aigc:
            payload["input"]["enable_aigc_tag"] = True
            if aigc_propagator:
                payload["input"]["aigc_propagator"] = aigc_propagator
            if aigc_propagate_id:
                payload["input"]["aigc_propagate_id"] = aigc_propagate_id

        self._add_bit_rate(payload["input"], config)
        self._add_synthesis_extras(payload["input"], raw_params, config, voice)

        # 请求
        if not api_key or not workspace_id:
            logger.error(f"{self.template_key}: api_key 或 workspace_id 未配置")
            return ""

        url = self._bailian_endpoint(workspace_id)
        headers = self._bailian_headers(api_key)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()

            audio_url = data.get("output", {}).get("audio", {}).get("url")
            if not audio_url:
                logger.error(f"{self.template_key} API 未返回音频 URL: {data}")
                return ""

            return await self._download_audio(audio_url, format_type, config, timeout)

        except httpx.TimeoutException as e:
            logger.error(f"{self.template_key} API 超时 (超时设置: {timeout}s): {e}")
            return ""
        except Exception as e:
            logger.error(
                f"{self.template_key} API 调用失败: {e}\n{traceback.format_exc()}"
            )
            return ""

    async def _download_audio(
        self, url: str, fmt: str, config: dict, timeout: int = 60
    ) -> str:
        """下载音频文件到本地存储。

        该方法负责从指定的 URL 下载音频文件，并将其保存到本地 TTS 增强器目录中。
        文件名包含时间戳以确保唯一性。

        Args:
            url (str): 音频文件的下载 URL
            fmt (str): 音频文件格式（如 "wav"、"mp3" 等）
            config (dict): 供应商配置字典，需包含 `_data_dir` 以指定保存路径
            timeout (int, optional): 下载超时时间，默认为 60 秒

        Returns:
            str: 下载后的音频文件路径，失败时返回空字符串
        """
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(url)
                resp.raise_for_status()

            return save_audio_bytes(config.get("_data_dir", ""), resp.content, fmt)

        except Exception as e:
            logger.error(f"下载音频失败: {e}")
            return ""

    # ————————————————————————

    # ———————— 参数验证 ————————
    def _validate_extra_params(self, params: dict) -> tuple[bool, str]:
        """子类可追加模型专属工具参数校验。"""
        return True, ""

    def _sanitize_extra_params(self, params: dict, sanitized: dict[str, Any]) -> None:
        """子类可追加模型专属工具参数清洗。"""
        return None

    def validate_params(self, params: dict) -> tuple[bool, str]:
        """验证语音合成参数的有效性。

        该方法检查传入的参数是否符合百炼 Speech Synthesizer 的要求，
        包括音量范围、语速范围和语言代码的有效性。

        Args:
            params (dict): 待验证的语音合成参数字典

        Returns:
            tuple[bool, str]: 验证结果，第一个元素表示是否通过验证，
                              第二个元素是错误信息（验证失败时）
        """
        if "instruction" in params and params["instruction"] is not None:
            instruction = params["instruction"]
            if not isinstance(instruction, str):
                return (
                    False,
                    f"instruction 必须是字符串。当前值: {instruction}",
                )
            length = self._count_text_chars(instruction)
            if length > MAX_INSTRUCTION_CHARS:
                return (
                    False,
                    (
                        "instruction 超过百炼上限：按汉字 2 字符、其他字符 1 字符计算，"
                        f"当前 {length} 字符，上限 {MAX_INSTRUCTION_CHARS} 字符。"
                        "请精简指令后重试。"
                    ),
                )

        if "volume" in params:
            vol = self._as_int(params["volume"])
            if vol is None or not (0 <= vol <= 100):
                return (
                    False,
                    f"volume 必须是 0-100 之间的整数。当前值: {params['volume']}",
                )

        if "rate" in params:
            rate = self._as_float(params["rate"])
            if rate is None or not (0.5 <= rate <= 2.0):
                return (
                    False,
                    f"rate 必须是 0.5-2.0 之间的数字。当前值: {params['rate']}",
                )

        if "pitch" in params:
            pitch = self._as_float(params["pitch"])
            if pitch is None or not (0.5 <= pitch <= 2.0):
                return (
                    False,
                    f"pitch 必须是 0.5-2.0 之间的数字。当前值: {params['pitch']}",
                )

        if "language_hints" in params:
            hints = params["language_hints"]
            if not isinstance(hints, list):
                return False, f"language_hints 必须是一个列表。当前值: {hints}"
            for lang in hints:
                if lang not in self.VALID_LANGS:
                    return (
                        False,
                        f"不支持的语言代码: {lang}，支持: {', '.join(self.VALID_LANGS)}",
                    )

        if "enable_markdown_filter" in params:
            if self._as_bool(params["enable_markdown_filter"]) is None:
                return False, (
                    "enable_markdown_filter 必须是布尔值。"
                    f"当前值: {params['enable_markdown_filter']}"
                )

        return self._validate_extra_params(params)

    def sanitize_params(self, params: dict) -> dict:
        """清理和规范化语音合成参数。

        该方法对输入的参数进行清理，确保所有参数都符合 API 要求：
        - 移除无效的参数值
        - 保留有效的参数值
        - 记录被移除的无效参数

        Args:
            params (dict): 待清理的语音合成参数字典

        Returns:
            dict: 清理后的语音合成参数字典
        """
        sanitized = {}
        sanitized["text"] = params.get("text", "")
        instruction = params.get("instruction", "")
        if isinstance(instruction, str):
            instruction = instruction.strip()
            if self._count_text_chars(instruction) > MAX_INSTRUCTION_CHARS:
                logger.warning(
                    f"instruction 超过百炼上限 {MAX_INSTRUCTION_CHARS} 字符"
                    f"（汉字按 2 计，当前 {self._count_text_chars(instruction)}），"
                    "已截断"
                )
                instruction = self._truncate_instruction(instruction)
            sanitized["instruction"] = instruction
        else:
            if instruction:
                logger.warning(f"丢弃非法的 instruction 参数: {instruction}")
            sanitized["instruction"] = ""
        if "volume" in params:
            vol = self._as_int(params["volume"])
            if vol is not None and 0 <= vol <= 100:
                sanitized["volume"] = vol
            else:
                logger.warning(f"丢弃非法的 volume 参数: {params['volume']}")

        if "rate" in params:
            rate = self._as_float(params["rate"])
            if rate is not None and 0.5 <= rate <= 2.0:
                sanitized["rate"] = rate
            else:
                logger.warning(f"丢弃非法的 rate 参数: {params['rate']}")

        if "pitch" in params:
            pitch = self._as_float(params["pitch"])
            if pitch is not None and 0.5 <= pitch <= 2.0:
                sanitized["pitch"] = pitch
            else:
                logger.warning(f"丢弃非法的 pitch 参数: {params['pitch']}")

        if "language_hints" in params:
            hints = params["language_hints"]
            if isinstance(hints, list):
                valid_hints = [lang for lang in hints if lang in self.VALID_LANGS]
                if valid_hints:
                    sanitized["language_hints"] = valid_hints
                else:
                    logger.warning(f"丢弃非法的 language_hints 参数: {hints}")

        if "enable_markdown_filter" in params:
            flag = self._as_bool(params["enable_markdown_filter"])
            if flag is not None:
                sanitized["enable_markdown_filter"] = flag
            else:
                logger.warning(
                    f"丢弃非法的 enable_markdown_filter 参数: "
                    f"{params['enable_markdown_filter']}"
                )

        self._sanitize_extra_params(params, sanitized)

        return sanitized

    # ————————————————————————

    # ———————— 音色管理 ————————

    async def create_voice(self, params: dict) -> dict:
        """根据参数确定是声音克隆还是声音设计，并调用对应的创建方法。

        Args:
            params (dict): 创建音色的参数字典，包含以下键：
                - model (str, optional): 模型后缀，如 'flash' 或 'plus'
                - prefix (str): 音色前缀，必填，字母数字且长度不超过 10
                - language_hints (list, optional): 语言提示列表
                - mode (str, optional): 创建模式，'clone' 或 'design'，若不指定则根据参数自动推断
                - audio_data_url (str, optional): 声音克隆时的音频 Data URL（mode='clone' 时必填）
                - voice_prompt (str, optional): 声音设计时的提示词（mode='design' 时必填）
                - preview_text (str, optional): 声音设计时的预览文本
                - sample_rate (int, optional): 声音设计时的采样率
                - response_format (str, optional): 声音设计时的响应格式
                - enable_volume_normalization (bool, optional): 声音克隆时是否启用音量归一化
                - enable_preprocess (bool, optional): 声音克隆时是否启用预处理
                - max_prompt_audio_length (float, optional): 声音克隆时的最大提示音频长度

        Returns:
            dict: 创建结果字典，包含 'voice_id' 和 'extra' 等信息

        Raises:
            ValueError: 如果缺少必填参数或参数格式不合法
            RuntimeError: 如果 API 请求失败
        """
        workspace_id = self.entry.get("workspace_id", "")
        api_key = self.entry.get("api_key", "")
        if not workspace_id or not api_key:
            raise ValueError("workspace_id 和 api_key 不能为空")

        # 公共参数
        target_model = self._resolve_target_model(params)
        prefix = params.get("prefix")
        if not prefix:
            raise ValueError("prefix 为必填参数")
        if not prefix.isalnum() or len(prefix) > 10:
            raise ValueError("prefix 必须为字母数字，且长度不超过10")

        raw_language_hints = params.get("language_hints", [])
        if self.SUPPORTS_CLONE_LANGUAGE_HINTS:
            if not isinstance(raw_language_hints, list):
                raise ValueError("language_hints 必须为列表")
            for hint in raw_language_hints:
                if hint not in self.VALID_LANGS:
                    raise ValueError("language_hints 包含不支持的语种")
            language_hints = raw_language_hints
        else:
            if raw_language_hints:
                logger.debug(
                    f"{self.template_key} 不支持复刻 language_hints，已忽略传入值"
                )
            language_hints = []

        mode = params.get("mode")

        # 兼容
        if mode is None:
            if "voice_prompt" in params and "preview_text" in params:
                mode = "design"
            else:
                mode = "clone"

        if mode == "design":
            if not self.SUPPORTS_VOICE_DESIGN:
                raise ValueError("当前模型不支持声音设计，请使用声音复刻")
            # 声音设计分支
            voice_prompt = params.get("voice_prompt")
            if not voice_prompt:
                raise ValueError("voice_prompt 为必填参数")

            # 声音设计的 language_hints 只支持中英文
            for hint in language_hints:
                if hint not in ["zh", "en"]:
                    raise ValueError("声音设计的 language_hints 只支持中英文")
            preview_text = params.get("preview_text", "欢迎使用声音设计功能")
            sample_rate = params.get("sample_rate", 24000)
            response_format = params.get("response_format", "wav")

            return await self._create_voice_by_design(
                target_model=target_model,
                prefix=prefix,
                language_hints=language_hints,
                voice_prompt=voice_prompt,
                preview_text=preview_text,
                sample_rate=sample_rate,
                response_format=response_format,
            )
        elif mode == "clone":
            # 声音克隆分支：仅接受 Data URL，避免依赖公网文件服务器。
            audio_data_url = params.get("audio_data_url")
            if not audio_data_url:
                raise ValueError("audio_data_url 为必填参数")
            enable_volume_normalization = params.get(
                "enable_volume_normalization", False
            )
            enable_preprocess = (
                bool(params.get("enable_preprocess", False))
                if self.SUPPORTS_CLONE_PREPROCESS
                else False
            )
            max_prompt_audio_length = (
                params.get("max_prompt_audio_length")
                if self.SUPPORTS_CLONE_MAX_PROMPT_AUDIO_LENGTH
                else None
            )

            return await self._create_voice_by_clone(
                target_model=target_model,
                prefix=prefix,
                language_hints=language_hints,
                audio_data_url=audio_data_url,
                enable_volume_normalization=enable_volume_normalization,
                enable_preprocess=enable_preprocess,
                max_prompt_audio_length=max_prompt_audio_length,
            )
        else:
            raise ValueError("未知模式的声音创建请求")

    async def _create_voice_by_clone(
        self,
        target_model: str,
        prefix: str,
        language_hints: list,
        audio_data_url: str,
        enable_volume_normalization: bool,
        enable_preprocess: bool,
        max_prompt_audio_length: float | None,
    ) -> dict:
        """通过 Data URL 方式复刻音色。

        Args:
            target_model (str): 目标模型名称，如 'qwen-audio-3.0-tts-flash'
            prefix (str): 音色前缀
            language_hints (list): 语言提示列表
            audio_data_url (str): Base64 编码的参考音频 Data URL
            enable_volume_normalization (bool): 是否启用音量归一化
            enable_preprocess (bool): 是否启用音频预处理
            max_prompt_audio_length (float | None): 最大提示音频长度（秒），为 None 时不限制

        Returns:
            dict: 创建结果字典，包含 'voice_id' 和 'extra' 等信息

        Raises:
            ValueError: Data URL 格式、MIME 类型、Base64 数据或文件大小不合法
            RuntimeError: 如果 API 请求失败、未返回 voice_id，或部署超时 / 失败
        """
        mime_type, audio_size = _validate_clone_data_url(audio_data_url)
        workspace_id = self.entry.get("workspace_id", "")
        payload = {
            "model": "voice-enrollment",
            "input": {
                "action": "create_voice",
                "target_model": target_model,
                "prefix": prefix,
                "audio": audio_data_url,
                "enable_volume_normalization": str(enable_volume_normalization).lower(),
            },
        }
        if self.SUPPORTS_CLONE_LANGUAGE_HINTS and language_hints:
            payload["input"]["language_hints"] = language_hints
        if self.SUPPORTS_CLONE_PREPROCESS and enable_preprocess:
            payload["input"]["enable_preprocess"] = True
        if (
            self.SUPPORTS_CLONE_MAX_PROMPT_AUDIO_LENGTH
            and max_prompt_audio_length is not None
        ):
            if not isinstance(max_prompt_audio_length, (int, float)):
                raise ValueError("max_prompt_audio_length 必须为数字")
            if 3.0 <= max_prompt_audio_length <= 30.0:
                payload["input"]["max_prompt_audio_length"] = float(
                    max_prompt_audio_length
                )
            else:
                raise ValueError("max_prompt_audio_length 必须在 3.0 到 30.0 之间")

        safe_payload = {
            **payload,
            "input": {
                **payload["input"],
                "audio": f"<Data URL {mime_type}, {audio_size} bytes>",
            },
        }
        try:
            logger.debug(f"创建音色请求: {safe_payload}")
            data = await self._post_customization(
                payload, timeout=60, workspace_id=workspace_id
            )
        except RuntimeError:
            raise
        except Exception as e:
            safe_error = _redact_data_urls(str(e))
            raise RuntimeError(f"请求异常: {safe_error}")

        voice_id = data.get("output", {}).get("voice_id")
        if not voice_id:
            safe_data = _redact_data_urls(data)
            raise RuntimeError(f"创建音色失败: {safe_data}")

        # 百炼复刻音色创建后处于 DEPLOYING，部署为异步过程。后端创建即返回初始
        # 状态 DEPLOYING，由前端轮询 /voice/query 展示真实审核进度，后端不阻塞
        # 等待部署（避免最长 120s 的请求阻塞，也不耦合供应商特有轮询逻辑）。
        # 优先采用百炼 create 响应里的真实状态（秒回 OK 时无需空等多一轮），缺省
        # 退化为 DEPLOYING 以维持「创建即轮询」的前端契约。
        return {
            "voice_id": voice_id,
            "status": data.get("output", {}).get("status", "DEPLOYING"),
            "extra": data.get("output", {}),
        }

    async def query_voice(self, voice_id: str) -> str:
        """查询单个百炼音色的部署状态。

        对应 ``voice-enrollment`` 模型的 ``query_voice`` 动作，用于确认复刻 / 设计
        音色是否已完成部署（``OK``）或仍在处理（``DEPLOYING``）/ 失败（``UNDEPLOYED``）。

        Args:
            voice_id (str): 待查询的音色 ID

        Returns:
            str: 音色状态字符串，取值如 ``OK``（部署完成）/ ``DEPLOYING``（部署中）
            / ``UNDEPLOYED``（审核未通过等终态失败）

        Raises:
            ValueError: 如果 workspace_id、api_key 或 voice_id 为空
            RuntimeError: 如果 API 请求失败或未返回 status
        """
        workspace_id = self.entry.get("workspace_id", "")
        api_key = self.entry.get("api_key", "")
        if not workspace_id or not api_key or not voice_id:
            raise ValueError("workspace_id, api_key, voice_id 不能为空")

        url = self._bailian_customization_url(workspace_id)
        headers = self._bailian_headers(api_key)
        payload = {
            "model": "voice-enrollment",
            "input": {"action": "query_voice", "voice_id": voice_id},
        }

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        status = data.get("output", {}).get("status")
        if not status:
            raise RuntimeError(
                f"查询音色状态失败，未返回 status: {_redact_data_urls(data)}"
            )
        return status

    async def _create_voice_by_design(
        self,
        target_model: str,
        prefix: str,
        language_hints: list,
        voice_prompt: str,
        preview_text: str,
        sample_rate: int,
        response_format: str,
    ) -> dict:
        """通过声音设计方式创建音色。

        Args:
            target_model (str): 目标模型名称，如 'qwen-audio-3.0-tts-plus'
            prefix (str): 音色前缀
            language_hints (list): 语言提示列表（仅支持 'zh' 和 'en'）
            voice_prompt (str): 声音设计的提示词
            preview_text (str): 预览合成的文本
            sample_rate (int): 采样率
            response_format (str): 响应音频格式（如 'wav'）

        Returns:
            dict: 创建结果字典，包含 'voice_id'、'preview_audio' 和 'extra' 等信息

        Raises:
            RuntimeError: 如果 API 请求失败或未返回 voice_id
        """
        workspace_id = self.entry.get("workspace_id", "")
        api_key = self.entry.get("api_key", "")

        url = self._bailian_customization_url(workspace_id)
        headers = self._bailian_headers(api_key)

        # 注：官方文档只对 input.instruction 明确了「汉字 2 / 其他 1」的加权口径；
        # voice_prompt 的 500 上限暂沿用本适配器覆写的同口径（与前端提示文案一致），
        # 若后续官方明确按纯字符数计，仅需调整此处校验。
        self.validate_text_length(
            text=voice_prompt, max_len=500, field_name="voice_prompt"
        )
        payload = {
            "model": "voice-enrollment",
            "input": {
                "action": "create_voice",
                "target_model": target_model,
                "voice_prompt": voice_prompt,
                "preview_text": preview_text,
                "prefix": prefix,
            },
            "parameters": {
                "sample_rate": sample_rate,
                "response_format": response_format,
            },
        }
        if language_hints:
            # 语言提示作为 input 下的 language_hints
            payload["input"]["language_hints"] = language_hints

        async with httpx.AsyncClient(timeout=30) as client:
            logger.debug(f"创建声音设计音色请求: {payload}")
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code != 200:
                try:
                    error_msg = resp.json()
                except Exception:
                    error_msg = resp.text
                raise RuntimeError(
                    f"百炼设计 API 错误 (HTTP {resp.status_code}): "
                    f"{_redact_data_urls(error_msg)}"
                )
            data = resp.json()

        voice_id = data.get("output", {}).get("voice_id")
        preview_audio = data.get("output", {}).get("preview_audio")
        if not voice_id:
            raise RuntimeError(f"创建音色失败，未返回 voice_id: {data}")

        # 百炼声音设计音色创建后同样处于 DEPLOYING，部署为异步过程。后端创建即
        # 返回初始状态 DEPLOYING，由前端轮询 /voice/query 展示真实审核进度，
        # 后端不阻塞等待部署。优先采用百炼真实状态，缺省退化为 DEPLOYING。
        return {
            "voice_id": voice_id,
            "preview_audio": preview_audio,
            "status": data.get("output", {}).get("status", "DEPLOYING"),
            "extra": data.get("output", {}),
        }

    async def list_voice(self, **kwargs) -> dict:
        """查询百炼音色列表。

        Args:
            **kwargs: 查询参数，支持以下键：
                - prefix (str, optional): 按前缀过滤音色
                - page_size (int, optional): 每页数量，默认 20
                - page_index (int, optional): 页码索引，默认 0

        Returns:
            dict: 包含 'items'（音色列表）和 'total'（音色总数）的字典

        Raises:
            ValueError: 如果 workspace_id 或 api_key 未配置
            httpx.HTTPStatusError: 如果 API 请求返回非 200 状态码
        """
        workspace_id = self.entry.get("workspace_id", "")
        api_key = self.entry.get("api_key", "")
        if not workspace_id or not api_key:
            raise ValueError("workspace_id 和 api_key 不能为空")

        prefix = kwargs.get("prefix", "")
        page_size = kwargs.get("page_size", 20)
        page_index = kwargs.get("page_index", 0)

        url = self._bailian_customization_url(workspace_id)
        headers = self._bailian_headers(api_key)
        payload = {
            "model": "voice-enrollment",
            "input": {
                "action": "list_voice",
                "page_size": page_size,
                "page_index": page_index,
            },
        }
        if prefix:
            payload["input"]["prefix"] = prefix

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        voice_list = data.get("output", {}).get("voice_list", [])
        items = []
        for v in voice_list:
            voice_id = v.get("voice_id")

            # 只保留 MODEL_NAME 开头的音色
            if voice_id.startswith(self.MODEL_NAME):
                items.append(
                    {
                        "voice_id": v.get("voice_id"),
                        "created_at": v.get("gmt_create"),
                        "updated_at": v.get("gmt_modified"),
                        "status": v.get("status", "UNKNOWN"),
                    }
                )
        return {"items": items, "total": len(items)}

    async def delete_voice(self, **kwargs) -> bool:
        """删除百炼音色。

        Args:
            **kwargs: 删除参数，支持以下键：
                - voice_id (str): 待删除的音色 ID，必填

        Returns:
            bool: 删除成功返回 True

        Raises:
            ValueError: 如果 workspace_id、api_key 或 voice_id 为空
            httpx.HTTPStatusError: 如果 API 请求返回非 200 状态码
        """
        workspace_id = self.entry.get("workspace_id", "")
        api_key = self.entry.get("api_key", "")
        voice_id = kwargs.get("voice_id")
        if not workspace_id or not api_key or not voice_id:
            raise ValueError("workspace_id, api_key, voice_id 不能为空")

        url = self._bailian_customization_url(workspace_id)
        headers = self._bailian_headers(api_key)
        payload = {
            "model": "voice-enrollment",
            "input": {"action": "delete_voice", "voice_id": voice_id},
        }
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()

            # 百炼删除成功会返回 {}，无错误即为成功
            return True

    def _extract_model_from_voice_id(self, voice_id: str) -> str | None:
        """从音色 ID 中提取模型版本 (flash/plus)。

        Args:
            voice_id (str): 音色 ID 字符串

        Returns:
            str | None: 如果识别到 'flash' 或 'plus' 则返回对应字符串，否则返回 None
        """
        if not voice_id or not voice_id.startswith(self.MODEL_NAME):
            return None
        parts = voice_id.split("-")
        name_parts = self.MODEL_NAME.split("-")
        version = parts[len(name_parts)]
        if version in ("flash", "plus"):
            return version
        return None

    # ————————————————————————
