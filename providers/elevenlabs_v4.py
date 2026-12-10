"""Eleven v4 TTS 适配器模块。

封装 ``ElevenLabsV4Adapter``，对接 Eleven 的
``POST /v1/text-to-speech/{voice_id}`` 接口（非流式 convert）。

核心要点
--------
- 端点：``{base_url}/v1/text-to-speech/{voice_id}``（base_url 默认 api.elevenlabs.io）
- 鉴权：``xi-api-key`` 请求头（**不是** Bearer）
- 模型不在 body 默认，必须显式传 model_id（eleven_v4 / eleven_v4_turbo）
- v4 用文本内 [标签]、标点与大小写控制情绪、语气和停顿
- output_format 由 codec + 采样率/码率组合（仅容器格式 mp3/wav/opus）
- 音频效果（audio_effects）ID 通过 GET /v1/audio-effects/catalog 实时拉取
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from astrbot.api import logger

from .base import TTSProviderAdapter
from .utils.audio import save_audio_bytes
from .utils.http import extract_error_message

# Eleven TTS 路径（非流式 convert）
API_PATH = "/v1/text-to-speech"

# 支持的容器编码（裸 PCM/ulaw/alaw 无文件头，Record 无法播放，故不暴露）
OUTPUT_EXT = {"mp3": "mp3", "wav": "wav", "opus": "opus"}

# audio_effects catalog 缓存 TTL（秒）——仅作默认值；实际值由配置 catalog_ttl 覆盖。
CATALOG_TTL = 300
# audio_effects catalog 拉取超时（秒）——仅作默认值；实际值由配置 catalog_fetch_timeout 覆盖。
CATALOG_FETCH_TIMEOUT = 5

# audio_effects catalog **类级**缓存：键为 (base_url, api_key)，值为 {"catalog":..., "ts":...}。
# 必须放在类级（而非实例级）——ProviderFactory 每次合成都会新建适配器实例
# （providers/__init__.py 的 adapter_cls(entry)），实例级缓存永远跨不过一次合成，
# 300s TTL 形同虚设。类级缓存让 TTL 真正生效，同一账号/区域只打一次 API。
_CATALOG_CACHE: dict[tuple[str, str], dict] = {}
# 同一 key 的并发预热去重：存实际运行中的 fetch 任务（供 ensure_catalog_ready 等待），
# 避免事件循环内重复拉取；任务完成后移除。
_CATALOG_INFLIGHT: dict[tuple[str, str], "asyncio.Task"] = {}

# 未预热 / 预热失败 / 已过期时 _get_catalog 直接返回 None，调用方据此**不暴露**
# audio_effects 参数（工具 schema 与 SubAgent 提示词都不出现该字段），避免向
# SubAgent 提供对当前账号/区域可能不存在的猜测性 effect ID（服务端会 404）。只有
# 预热成功、缓存命中时才返回实时目录，参数才会暴露。

# 可选采样率 / 码率白名单（用于脏数据兜底）
WAV_SAMPLE_RATES = (8000, 16000, 22050, 24000, 32000, 44100, 48000)
OPUS_BITRATES = (32, 64, 96, 128, 192)


class ElevenLabsV4Adapter(TTSProviderAdapter):
    """Eleven v4 / v4 Turbo TTS 适配器。"""

    DISPLAY_NAME = "Eleven v4"
    TOOL_EXTRA_FIELDS = frozenset({"language_code"})

    # audio_effects 开启且 catalog 就绪时，工具 schema 会动态多出这 6 个字段。
    # 与 get_tool_schema() 共用，避免声明与 schema 两处硬编码漂移。
    AUDIO_EFFECT_FIELDS = frozenset(
        {
            "filter_preset_id",
            "environment_id",
            "background_noise_id",
            "distance",
            "send_level",
            "pan",
        }
    )

    def __init__(self, entry: dict) -> None:
        super().__init__(entry)

    def tool_extra_fields(self) -> frozenset[str]:
        """按运行时状态返回实际字段：catalog 就绪时含 6 个 audio_effects 字段。"""
        if self.entry.get("use_audio_effects") and self._get_catalog():
            return self.TOOL_EXTRA_FIELDS | self.AUDIO_EFFECT_FIELDS
        return self.TOOL_EXTRA_FIELDS

    # ————————————————————————————————
    # 工具 Schema 与 SubAgent 提示词
    # ————————————————————————————————

    def get_tool_schema(self) -> Any:
        """返回 tts_enhance 工具。

        文本内联 [情绪标签] / /IPA/ / 标点与音频标签控制表达；audio_effects 仅在
        use_audio_effects 开启时，通过实时拉取的 catalog 动态生成枚举。

        Returns:
            FunctionTool 实例（name=tts_enhance），或 None。
        """
        properties: dict[str, Any] = {
            "text": {
                "type": "string",
                "description": (
                    "合成文本（必填）。情绪/风格用方括号标签直接写进此处，"
                    "如 [whispering]、[excited][laughing]、[warm and happy]；"
                    "专有名词可用正斜杠包裹的 IPA 指定发音，如 /ˌbaɪoʊˈkemɪstri/；"
                    "停顿用省略号、破折号、短句或 [short pause]/[long pause] 控制。"
                ),
            },
            "language_code": {
                "type": "string",
                "description": (
                    "Eleven 支持的语言代码（自由文本，无枚举；模型不支持的代码会被"
                    "静默忽略）。v4 现覆盖 128 种语言（含藏语 bo、维吾尔语 ug、"
                    "爱尔兰语 ga、祖鲁语 zu 等），音色可跨语种合成；"
                    "留空则用供应商配置的默认语言。常用示例：zh、en、ja、ko、fr、yue、pt、es。"
                ),
            },
        }
        if self.entry.get("use_audio_effects"):
            self._maybe_warmup()
            catalog = self._get_catalog()
            if catalog:
                properties.update(
                    {
                        "filter_preset_id": {
                            "type": "string",
                            "enum": catalog["filter_presets"],
                            "description": "音色滤镜预设，如 phone、old_radio、robot。",
                        },
                        "environment_id": {
                            "type": "string",
                            "enum": catalog["environments"],
                            "description": "混响环境，如 small_room、hall、tunnel。",
                        },
                        "background_noise_id": {
                            "type": "string",
                            "enum": catalog["background_noises"],
                            "description": "背景噪声底音，如 cafe、keyboard、city。",
                        },
                        "distance": {
                            "type": "number",
                            "description": "说话者距离感，0（近）~1（远），默认 0。",
                            "minimum": 0,
                            "maximum": 1,
                        },
                        "send_level": {
                            "type": "number",
                            "description": "混响干湿比，仅 environment_id 生效；0 关混响，默认 1。",
                            "minimum": 0,
                            "maximum": 1,
                        },
                        "pan": {
                            "type": "number",
                            "description": "立体声像位置，-1（最左）~1（最右），默认 0。",
                            "minimum": -1,
                            "maximum": 1,
                        },
                    }
                )
        return self.build_enhance_tool(
            "为 Eleven 语音合成提供增强参数。"
            "情绪/风格请用方括号标签直接写进 text（如 [whispering]、[excited]）；"
            "仅在开启音频效果时填写 filter_preset_id / environment_id / "
            "background_noise_id / distance / send_level / pan。",
            {"type": "object", "properties": properties, "required": ["text"]},
        )

    def get_subagent_system_prompt(self) -> str:
        """返回驱动 SubAgent 的系统提示词（含按需注入的音频效果指引）。

        SubAgent 只能看到工具 schema 与本提示词，看不到插件配置，因此不在此
        处提及「配置」。音频效果字段是否可用完全由工具 schema 决定；当开启且
        成功拉取 catalog 时，再拼接实时 ID 枚举注入本提示词。
        """
        prompt = (
            "你是语音合成参数优化助手，负责为 Eleven 准备合成参数。"
            "Eleven v4 通过文本内联方括号标签表达情绪与风格，请调用 `tts_enhance` 工具：\n"
            "- text 必填，为待合成文本；情绪/风格标签（如 [whispering]、[excited]、"
            "[warm and happy]）直接写进 text；\n"
            "- 专有名词可用 /IPA/ 标注发音；停顿用省略号、破折号、短句或 "
            "[short pause]/[long pause] 控制；\n"
            "- 若工具提供了音频效果相关字段，请从 schema 枚举中选取填写；\n"
            "根据对话内容与情绪，为合适的句子加 [标签] 来表达语气/情绪。直接调用工具，不要额外解释。\n\n"
            "参考能力说明：\n"
            f"{self.docs_content}"
        )
        fx_guidance = self._build_audio_effects_guidance()
        if fx_guidance:
            prompt += "\n\n" + fx_guidance
        return prompt

    def _build_audio_effects_guidance(self) -> str:
        """开启音频效果且 catalog 预热成功时，拼接可选值注入 SubAgent 提示。

        仅在 ``use_audio_effects`` 开启且 catalog 已成功预热（类级缓存命中）时返回
        非空字符串；未预热 / 预热失败时返回空（不注入），从而**不在提示词里暴露**
        audio_effects 字段（与工具 schema 行为一致，避免向 SubAgent 提供可能无效的
        猜测性 effect ID）。本方法同步读取缓存，绝不发起网络请求、绝不阻塞事件循环。

        Returns:
            音频效果使用指引（含 ID 枚举），或空字符串。
        """
        if not self.entry.get("use_audio_effects"):
            return ""
        self._maybe_warmup()
        catalog = self._get_catalog()
        if not catalog:
            return ""
        lines = [
            "## 音频效果（audio_effects）",
            "`tts_enhance` 工具提供了以下音频效果字段，请从给出的枚举中选取（不要臆造）：",
        ]
        if catalog["filter_presets"]:
            lines.append(
                f"- filter_preset_id（音色滤镜）：{', '.join(catalog['filter_presets'])}"
            )
        if catalog["environments"]:
            lines.append(
                f"- environment_id（混响环境）：{', '.join(catalog['environments'])}"
            )
        if catalog["background_noises"]:
            lines.append(
                f"- background_noise_id（背景噪声）：{', '.join(catalog['background_noises'])}"
            )
        lines.append("- distance：说话者距离感 0~1（默认 0）")
        lines.append("- send_level：混响干湿比 0~1，仅 environment_id 生效（默认 1）")
        lines.append("- pan：立体声像 -1（最左）~1（最右）（默认 0）")
        lines.append(
            "仅在需要营造空间感 / 底噪 / 音色滤镜时填写，不需要则留空；不要为了用而用。"
        )
        return "\n".join(lines)

    # ————————————————————————————————
    # 参数校验 / 清洗（契约要求输出仅含合法字段）
    # ————————————————————————————————

    def validate_params(self, params: dict) -> tuple[bool, str]:
        """校验 tts_enhance 工具参数。"""
        if "text" in params and not isinstance(params["text"], str):
            return False, "text 必须是字符串"
        if "language_code" in params and not isinstance(params["language_code"], str):
            return False, "language_code 必须是字符串"
        bounds = (("distance", 0.0, 1.0), ("send_level", 0.0, 1.0), ("pan", -1.0, 1.0))
        for key, lo, hi in bounds:
            val = params.get(key)
            if val is None:
                continue
            f = self._as_float(val)
            if f is None or not (lo <= f <= hi):
                return False, f"{key} 必须在 {lo}~{hi} 之间"
        return True, ""

    def sanitize_params(self, params: dict) -> dict:
        """清洗 tts_enhance 工具参数，仅保留合法字段。"""
        out: dict[str, Any] = {}
        text = params.get("text")
        if isinstance(text, str) and text.strip():
            out["text"] = text
        for key in ("filter_preset_id", "environment_id", "background_noise_id"):
            val = params.get(key)
            if isinstance(val, str) and val.strip():
                out[key] = val.strip()
        lang = params.get("language_code")
        if isinstance(lang, str) and lang.strip():
            out["language_code"] = lang.strip()
        bounds = (("distance", 0.0, 1.0), ("send_level", 0.0, 1.0), ("pan", -1.0, 1.0))
        for key, lo, hi in bounds:
            f = self._as_float(params.get(key))
            if f is not None and lo <= f <= hi:
                out[key] = f
        return out

    # ————————————————————————————————
    # audio_effects catalog 实时拉取
    # ————————————————————————————————

    def _catalog_url(self) -> str:
        """返回 audio_effects catalog 端点（base_url 可配置）。"""
        base = (self.entry.get("base_url") or "https://api.elevenlabs.io").rstrip("/")
        return f"{base}/v1/audio-effects/catalog"

    def _catalog_key(self) -> tuple[str, str]:
        """catalog 缓存键：按 base_url + api_key 区分（不同账号 / 区域的目录可能不同）。"""
        base = (self.entry.get("base_url") or "https://api.elevenlabs.io").rstrip("/")
        return (base, self.entry.get("api_key") or "")

    def _catalog_ttl(self) -> int:
        """返回 audio_effects 目录缓存 TTL（秒），可被配置 catalog_ttl 覆盖。

        非法 / 零 / 负 / 非整数值回退到模块默认 ``CATALOG_TTL``（300s）。
        """
        ttl = self._as_int(self.entry.get("catalog_ttl"))
        if isinstance(ttl, int) and ttl > 0:
            return ttl
        return CATALOG_TTL

    def _catalog_fetch_timeout(self) -> int:
        """返回目录拉取超时（秒），可被配置 catalog_fetch_timeout 覆盖。

        非法 / 零 / 负 / 非整数值回退到模块默认 ``CATALOG_FETCH_TIMEOUT``（5s）。
        """
        t = self._as_int(self.entry.get("catalog_fetch_timeout"))
        if isinstance(t, int) and t > 0:
            return t
        return CATALOG_FETCH_TIMEOUT

    def _get_catalog(self) -> dict[str, list[str]] | None:
        """同步读取 catalog：命中类级缓存（TTL 内）返回实时目录，否则返回 None。

        本方法**绝不发起网络请求、绝不阻塞事件循环**——它只在同步热路径
        （get_tool_schema / get_subagent_system_prompt）里被调用。未预热 / 预热
        失败 / 已过期时返回 None，调用方据此**不暴露** audio_effects 参数；预热
        成功后缓存命中才返回实时目录，参数才会暴露。

        Returns:
            包含三类效果 ID 列表的字典（缓存命中时），或 None（未就绪/失败时）。
        """
        key = self._catalog_key()
        cached = _CATALOG_CACHE.get(key)
        if cached is not None and (time.time() - cached["ts"]) < self._catalog_ttl():
            return cached["catalog"]
        return None

    async def _fetch_catalog(self) -> None:
        """异步拉取 audio_effects catalog 并写入类级缓存（带 proxy，失败静默降级）。

        仅在 ``ensure_catalog_warm`` 调度下运行；任何失败都仅告警并跳过，绝不抛
        异常影响调用方，也绝不阻塞事件循环（``await AsyncClient`` 让出控制权）。
        """
        api_key = self.entry.get("api_key")
        if not api_key:
            logger.warning("未配置 Eleven API Key，跳过 audio_effects 目录拉取")
            return
        try:
            async with httpx.AsyncClient(
                **self._http_kwargs(self._catalog_fetch_timeout())
            ) as client:
                resp = await client.get(
                    self._catalog_url(), headers={"xi-api-key": api_key}
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"拉取 audio_effects 目录失败（已降级：本次不暴露音频效果参数）: {e}"
            )
            return

        catalog = {
            "filter_presets": self._collect_ids(
                data.get("filter_presets", []), "filter_preset_id"
            ),
            "environments": self._collect_ids(
                data.get("environments", []), "environment_id"
            ),
            "background_noises": self._collect_ids(
                data.get("background_noises", []), "background_noise_id"
            ),
        }
        if not any(catalog.values()):
            logger.warning("audio_effects 目录为空或结构异常，本次不暴露音频效果参数")
            return
        _CATALOG_CACHE[self._catalog_key()] = {"catalog": catalog, "ts": time.time()}

    async def ensure_catalog_warm(self) -> None:
        """预热类级 catalog 缓存：未命中（或过期）才异步拉取，命中则直接返回。

        同一 key 并发只拉一次：若已有预热任务在跑，直接 ``await`` 它（不重复打 API）；
        否则新建 fetch 任务记入 ``_CATALOG_INFLIGHT``，完成后移除。任务失败/取消均
        不影响调用方（``_fetch_catalog`` 内部已吞掉所有异常）。
        """
        key = self._catalog_key()
        cached = _CATALOG_CACHE.get(key)
        if cached is not None and (time.time() - cached["ts"]) < self._catalog_ttl():
            return
        existing = _CATALOG_INFLIGHT.get(key)
        if existing is not None and not existing.done():
            # 已有预热在跑，等它完成即可（不重复拉取）
            await existing
            return
        task = asyncio.ensure_future(self._fetch_catalog())
        _CATALOG_INFLIGHT[key] = task
        try:
            await task
        finally:
            if _CATALOG_INFLIGHT.get(key) is task:
                _CATALOG_INFLIGHT.pop(key, None)

    async def ensure_catalog_ready(self, timeout: int | None = None) -> None:
        """合成前按配置超时有界等待 catalog 就绪（仅 ``use_audio_effects`` 开启时有效）。

        等到（缓存命中 / 预热完成）→ 本次合成的 ``get_tool_schema`` / SubAgent 提示词
        会**动态拼入** audio_effects 参数；超时未就绪 → 本次不暴露该参数，但预热任务
        不取消、继续在后台完成并写入类级缓存，**后续合成可命中**（解决「两次合成间隔
        超过 TTL 导致音频效果永不出现」的问题）。底层用 ``asyncio.wait(timeout=...)``
        而非 ``wait_for``：超时只结束「等待」，绝不取消底层预热协程。

        Args:
            timeout: 等待上限（秒）；为 ``None`` 或非法值时取配置 ``catalog_fetch_timeout``。
        """
        if not self.entry.get("use_audio_effects"):
            return
        if self._get_catalog() is not None:
            return
        t = (
            timeout
            if isinstance(timeout, (int, float)) and timeout > 0
            else self._catalog_fetch_timeout()
        )
        task = asyncio.ensure_future(self.ensure_catalog_warm())
        # asyncio.wait 超时不会取消 pending 的 task，使其继续后台预热
        await asyncio.wait({task}, timeout=t)

    def _maybe_warmup(self) -> None:
        """在同步热路径里非阻塞地触发 catalog 预热（fire-and-forget）。

        ``get_tool_schema`` / ``get_subagent_system_prompt`` 是同步方法，但运行在
        async 事件循环内；这里拿到运行中的 loop 后 ``create_task`` 即可，不会阻塞
        循环。无运行 loop（如离线单测）时直接跳过，不阻塞；未预热时
        ``get_tool_schema`` 按缓存未命中逻辑不暴露 audio_effects 参数。
        """
        if not self.entry.get("use_audio_effects"):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(self.ensure_catalog_warm())

    def _invalidate_catalog_cache(self) -> None:
        """失效本账号/区域的 audio_effects catalog 缓存。

        当合成因某个 effect ID 被下架/无效而 404 时调用，使下一次同步热路径
        （``get_tool_schema`` / ``get_subagent_system_prompt``）重新拉取目录，
        拿到修正后的 ID 列表，避免持续向 SubAgent 提供坏 ID。
        """
        _CATALOG_CACHE.pop(self._catalog_key(), None)

    @staticmethod
    def _error_references_audio_effects(response: "httpx.Response") -> bool:
        """判断错误响应是否指向 audio_effects 字段（而非 voice_id 等其它 404）。

        官方文档：未知/已下架 effect ID 返回 404，且 ``param`` 指明相应字段。按
        ``param`` 字段精确判定（支持顶层或嵌在 ``detail`` 对象内），避免把 ``msg``
        里偶然出现 “audio_effects” 字样的 voice_id 错误误判为 effect 错误（那样会多打
        一次无意义的重试请求）。解析失败或无 ``param`` 时保守返回 ``False``（不重试）。
        """
        try:
            body = response.json()
        except Exception:  # noqa: BLE001
            return False
        if not isinstance(body, dict):
            return False
        # param 可能在顶层，也可能嵌在 detail（对象）里；二者都取
        param = body.get("param")
        detail = body.get("detail")
        if param is None and isinstance(detail, dict):
            param = detail.get("param")
        return isinstance(param, str) and param.startswith("audio_effects")

    @staticmethod
    def _collect_ids(items: Any, id_key: str) -> list[str]:
        """从 catalog 分类列表中提取 ID（容忍 None / 缺字段 / description 为 null）。"""
        ids: list[str] = []
        if not isinstance(items, list):
            return ids
        for item in items:
            if isinstance(item, dict):
                vid = item.get(id_key)
                if isinstance(vid, str) and vid:
                    ids.append(vid)
        return ids

    @staticmethod
    def _clamp(value: float | None, lo: float, hi: float, default: float) -> float:
        """将数值夹紧到 [lo, hi]，None 或非数值回退 default，越界告警。

        Args:
            value: 待夹紧的值（已转换为 float 或 None）。
            lo: 下界。
            hi: 上界。
            default: value 为 None 时的回退值。

        Returns:
            夹紧后的浮点数。
        """
        if value is None:
            return default
        if value < lo or value > hi:
            logger.warning(f"参数 {value} 超出允许范围 [{lo},{hi}]，已夹紧到边界")
            return lo if value < lo else hi
        return value

    # ————————————————————————————————
    # 语音合成
    # ————————————————————————————————

    def _http_kwargs(self, timeout: int) -> dict:
        """构造 httpx.AsyncClient 关键字参数，统一注入代理（若已配置）。"""
        kwargs: dict[str, Any] = {"timeout": timeout}
        proxy = self.entry.get("proxy")
        if isinstance(proxy, str) and proxy.strip():
            kwargs["proxy"] = proxy.strip()
        return kwargs

    def _compose_output_format(self, config: dict) -> str:
        """根据 codec + 采样率/码率组合 Eleven output_format 字符串。

        Args:
            config: 供应商配置（含 output_codec 及其条件子项）。

        Returns:
            形如 mp3_44100_128 / wav_44100 / opus_48000_128 的字符串。
        """
        codec = config.get("output_codec", "mp3")
        if codec == "wav":
            sr = self._as_int(config.get("wav_sample_rate", 44100)) or 44100
            if sr not in WAV_SAMPLE_RATES:
                sr = 44100
            return f"wav_{sr}"
        if codec == "opus":
            br = self._as_int(config.get("opus_bitrate", 128)) or 128
            if br not in OPUS_BITRATES:
                br = 128
            return f"opus_48000_{br}"
        # mp3：采样率决定可用码率（22050→32、24000→48、44100→可选）。
        # 位深选项仅在 44100 时由 schema 的 condition 开放，故无需跨组合回退。
        sr = self._as_int(config.get("mp3_sample_rate", 44100)) or 44100
        if sr == 44100:
            br = self._as_int(config.get("mp3_bitrate", 128)) or 128
            if br not in (32, 64, 96, 128, 192):
                br = 128
        elif sr == 24000:
            br = 48
        elif sr == 22050:
            br = 32
        else:
            logger.warning(f"mp3 采样率 {sr} 不被接受，回退到 mp3_44100_128")
            sr, br = 44100, 128
        return f"mp3_{sr}_{br}"

    def _build_audio_effects(self, raw_params: dict) -> dict | None:
        """从工具参数组装 audio_effects（仅当任一字段被填）。

        Args:
            raw_params: SubAgent 返回的清洗后参数。

        Returns:
            audio_effects 字典，未填任何效果时返回 None。
        """
        fx: dict[str, Any] = {}
        for key in ("filter_preset_id", "environment_id", "background_noise_id"):
            val = raw_params.get(key)
            if isinstance(val, str) and val.strip():
                fx[key] = val.strip()
        bounds = (("distance", 0.0, 1.0), ("send_level", 0.0, 1.0), ("pan", -1.0, 1.0))
        for key, lo, hi in bounds:
            f = self._as_float(raw_params.get(key))
            if f is not None and lo <= f <= hi:
                fx[key] = f
        return fx or None

    async def call_api(
        self,
        text: str,
        raw_params: dict[str, Any],
        config: dict[str, Any],
        voice_id: str | None = None,
    ) -> str:
        """调用 Eleven TTS 合成语音并保存为本地音频文件。

        Returns:
            合成后的音频文件路径，失败时返回空字符串。
        """
        api_key = config.get("api_key")
        if not api_key:
            logger.error("Eleven API Key 未配置")
            return ""

        voice = voice_id or config.get("voice_id")
        if not voice:
            logger.error("Eleven voice_id 未配置")
            return ""
        try:
            # Eleven 音色 ID 以数字开头（如 21m00Tcm4TlvDq8ikWAM），
            # 故覆盖基类默认正则（要求首字符为字母）。
            self.validate_voice_id(voice, pattern=r"^[A-Za-z0-9]{8,256}$")
        except ValueError as e:
            logger.error(f"Eleven voice_id 非法: {e}")
            return ""

        final_text = raw_params.get("text") or text
        if not final_text:
            logger.error("TTS 文本为空")
            return ""

        base = (config.get("base_url") or "https://api.elevenlabs.io").rstrip("/")
        output_format = self._compose_output_format(config)
        url = f"{base}{API_PATH}/{voice}"
        # output_format 与 enable_logging 均为 query 参数（官方 spec：enable_logging
        # 在 query，不在 body；body 里的未知字段会被忽略，导致零留存开关失效）
        params: dict[str, str] = {"output_format": output_format}
        enable_logging = config.get("enable_logging", True)
        if isinstance(enable_logging, bool):
            params["enable_logging"] = "true" if enable_logging else "false"
        headers = {"xi-api-key": api_key, "Content-Type": "application/json"}

        model = config.get("model") or "eleven_v4"
        if model not in ("eleven_v4", "eleven_v4_turbo"):
            logger.warning(f"不支持的模型 {model}，回退到 eleven_v4")
            model = "eleven_v4"

        payload: dict[str, Any] = {
            "text": final_text,
            "model_id": model,
        }
        if config.get("use_voice_settings"):
            # 官方约束 stability / similarity_boost 均在 [0,1]；越界原样发出会 422，
            # 故在此夹紧到边界并告警（UI 滑块已限 [0,1]，这里是程序化/直连配置的兜底）。
            stability = self._clamp(
                self._as_float(config.get("stability", 0.5)), 0.0, 1.0, 0.5
            )
            similarity_boost = self._clamp(
                self._as_float(config.get("similarity_boost", 0.75)), 0.0, 1.0, 0.75
            )
            payload["voice_settings"] = {
                "stability": stability,
                "similarity_boost": similarity_boost,
                "use_speaker_boost": bool(config.get("use_speaker_boost", True)),
            }

        # 工具参数优先（逐句切换语言），否则回退到供应商配置的默认语言
        lang = raw_params.get("language_code") or config.get("language_code")
        if isinstance(lang, str) and lang.strip():
            payload["language_code"] = lang.strip()

        norm = config.get("apply_text_normalization", "auto")
        if norm in ("auto", "on", "off"):
            payload["apply_text_normalization"] = norm

        # seed 语义（Eleven 与百炼**不同**，勿按百炼的「-1 = 本地随机」理解）：
        # - 取值域 0~4294967295，只有落在该区间内才下发；
        # - -1 / 缺键 / 越界 → 不下发，由服务端随机（不是本地随机）；
        # 对比：百炼音频生成（qwen-audio-3.1-tts-next）的 -1 / 缺键 → 本地随机
        # 0~65535（见 providers/qwen_audio_3_1_tts_next.py）。
        seed = self._as_int(config.get("seed"))
        if isinstance(seed, int) and 0 <= seed <= 4294967295:
            payload["seed"] = seed

        use_pvc_as_ivc = config.get("use_pvc_as_ivc", False)
        if isinstance(use_pvc_as_ivc, bool):
            payload["use_pvc_as_ivc"] = use_pvc_as_ivc

        if config.get("use_pronunciation_dictionary"):
            pid = config.get("pronunciation_dictionary_id")
            pver = config.get("pronunciation_dictionary_version")
            if pid:
                locator: dict[str, Any] = {"pronunciation_dictionary_id": pid}
                if pver:
                    locator["version_id"] = pver
                payload["pronunciation_dictionary_locators"] = [locator]
            else:
                logger.warning("已启用发音词典但未提供 id，将忽略该参数")

        effects = self._build_audio_effects(raw_params)
        had_effects = effects is not None
        if had_effects:
            payload["audio_effects"] = effects

        timeout = self._as_int(config.get("timeout", 120)) or 120
        try:
            async with httpx.AsyncClient(**self._http_kwargs(timeout)) as client:
                resp = await client.post(
                    url, params=params, headers=headers, json=payload
                )
                resp.raise_for_status()
                content = resp.content
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            try:
                err = extract_error_message(e.response.json(), e.response.text)
            except Exception:  # noqa: BLE001
                err = e.response.text or str(e)
            # 优雅降级：未知/已下架 effect ID → 404 且错误指明 audio_effects 字段时，
            # 剥除 audio_effects 重试一次（用户仍拿到干净语音，只是不带效果）；同时失效
            # 该类 catalog 缓存，下次合成重新拉取拿到修正后的目录。429/422/400 及非
            # effect 的 404（如 voice_id 无效）一律不重试。
            if (
                status == 404
                and had_effects
                and self._error_references_audio_effects(e.response)
            ):
                logger.warning(
                    f"audio_effects ID 已被下架/无效({status})，已剥除效果并重试: {err}"
                )
                self._invalidate_catalog_cache()
                payload.pop("audio_effects", None)
                try:
                    async with httpx.AsyncClient(
                        **self._http_kwargs(timeout)
                    ) as client:
                        resp = await client.post(
                            url, params=params, headers=headers, json=payload
                        )
                        resp.raise_for_status()
                        content = resp.content
                except httpx.HTTPStatusError as e2:
                    try:
                        err2 = extract_error_message(
                            e2.response.json(), e2.response.text
                        )
                    except Exception:  # noqa: BLE001
                        err2 = e2.response.text or str(e2)
                    logger.error(
                        f"剥除 audio_effects 重试仍失败 ({e2.response.status_code}): {err2}"
                    )
                    return ""
                except httpx.TimeoutException:
                    logger.error(f"Eleven TTS 超时 (timeout={timeout}s)")
                    return ""
                except Exception as e2:  # noqa: BLE001
                    logger.error(f"Eleven TTS 调用失败: {e2}")
                    return ""
            else:
                logger.error(f"Eleven TTS 调用失败 ({status}): {err}")
                return ""
        except httpx.TimeoutException:
            logger.error(f"Eleven TTS 超时 (timeout={timeout}s)")
            return ""
        except Exception as e:  # noqa: BLE001
            logger.error(f"Eleven TTS 调用失败: {e}")
            return ""

        if not content:
            logger.error("Eleven 响应无音频数据")
            return ""

        ext = OUTPUT_EXT.get(config.get("output_codec", "mp3"), "mp3")
        return save_audio_bytes(config.get("_data_dir", ""), content, ext)
