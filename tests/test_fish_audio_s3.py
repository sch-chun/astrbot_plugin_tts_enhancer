"""Fish Audio S3 TTS 适配器离线测试（不依赖网络）。

验证：自动发现、能力文档、工具契约、参数清洗、模型/延迟解析、
S3 专属 payload（不发送采样/分块参数）、标签透传与格式参数。
"""

import json
import os
from pathlib import Path

import pytest
from astrbot_plugin_tts_enhancer.providers import ProviderFactory
from astrbot_plugin_tts_enhancer.providers.base import TTSProviderAdapter
from astrbot_plugin_tts_enhancer.providers.fish_audio_s3 import (
    FishAudioS3Adapter,
)

KEY = "fish_audio_s3"
ENTRY = {"__template_key": KEY, "api_key": "test-key", "reference_id": "voice-abc"}


def _make_adapter(**overrides):
    entry = dict(ENTRY, **overrides)
    return FishAudioS3Adapter(entry)


# ---------- 发现与契约 ----------


def test_discovery():
    ProviderFactory._discover_adapters()
    assert KEY in ProviderFactory._adapters
    assert issubclass(ProviderFactory._adapters[KEY], TTSProviderAdapter)
    assert ProviderFactory._adapters[KEY].__name__ == "FishAudioS3Adapter"


def test_docs_loaded_free_tier():
    """默认 S3 是 s3-pro-free 免费档：说明书标题带 Free，正文不含 speed/volume。"""
    adapter = _make_adapter()
    docs = adapter.docs_content
    assert docs.strip(), "缺少能力文档 docs/fish_audio_s3.md"
    assert docs.splitlines()[0] == "# Fish Audio S3 Free 能力说明"
    assert "speed" not in docs.lower()
    assert "volume" not in docs.lower()
    assert "不支持" not in docs
    assert "400" not in docs
    assert "<!--" not in docs
    assert "<whisper>" in docs
    assert "[laughing]" in docs
    assert "68" in docs
    assert "Tier 1" in docs
    assert "Markdown" in docs


def test_docs_loaded_paid_tier():
    """s3-pro 付费档：标题不带 Free，保留 speed/volume 两行，不出现免费档限制。"""
    adapter = _make_adapter(model="s3-pro")
    docs = adapter.docs_content
    assert docs.splitlines()[0] == "# Fish Audio S3 能力说明"
    assert "Free" not in docs
    assert "| `speed` |" in docs
    assert "| `volume` |" in docs
    assert "免费" not in docs
    assert "不支持" not in docs
    assert "400" not in docs
    assert "<!--" not in docs
    assert "68" in docs


def test_tool_schema_contract_free_tier():
    adapter = _make_adapter()
    tool = adapter.get_tool_schema()
    assert tool is not None
    assert tool.name == "tts_enhance"
    props = tool.parameters["properties"]
    assert set(props) == {"text", "language"}
    assert "text" in tool.parameters["required"]
    assert "speed" not in tool.description.lower()
    assert "volume" not in tool.description.lower()
    assert "免费" not in tool.description
    assert "不支持" not in tool.description
    for marker in (
        "<whisper>",
        "<emphasis>",
        "<soft>",
        "<fast>",
        "<slow>",
        "<stress>",
        "<forceful>",
        "[warm and happy]",
        "[long-break]",
    ):
        assert marker in tool.description
    assert "官方参考标签枚举" in tool.description
    assert "speaker" not in tool.description
    assert "-20~20" not in tool.description


def test_tool_schema_contract_paid_tier():
    adapter = _make_adapter(model="s3-pro")
    tool = adapter.get_tool_schema()
    props = tool.parameters["properties"]
    assert set(props) == {"text", "speed", "volume", "language"}
    assert "语速、音量与语言用对应字段控制。" in tool.description
    assert "免费" not in tool.description
    assert "不支持" not in tool.description
    assert "400" not in tool.description


def test_system_prompt_free_tier():
    adapter = _make_adapter()
    prompt = adapter.get_subagent_system_prompt()
    assert prompt.strip()
    assert "speed" not in prompt.lower()
    assert "volume" not in prompt.lower()
    assert "免费" not in prompt
    assert "不支持" not in prompt
    assert "400" not in prompt
    assert "<|" not in prompt
    assert "ja" in prompt
    assert "相对路径" in prompt


def test_system_prompt_paid_tier():
    adapter = _make_adapter(model="s3-pro")
    prompt = adapter.get_subagent_system_prompt()
    assert "speed 可选" in prompt
    assert "volume 可选" in prompt
    assert "免费" not in prompt
    assert "不支持" not in prompt
    assert "400" not in prompt


def test_tool_extra_fields_follows_tier():
    assert _make_adapter().tool_extra_fields() == frozenset({"language"})
    assert _make_adapter(model="s3-pro").tool_extra_fields() == frozenset(
        {"language", "speed", "volume"}
    )


async def test_tool_handler_free_tier_rejects_prosody_with_field_names():
    adapter = _make_adapter()
    result = await adapter._handle_enhance_tool(text="hi", speed=1.2)
    assert result.isError is True
    assert result.content[0].text == (
        "参数格式错误：免费模型（s3-pro-free）不支持 speed 参数。"
        "请修正后重新调用 tts_enhance 工具。"
    )

    result = await adapter._handle_enhance_tool(text="hi", volume=-3)
    assert result.isError is True
    assert "免费模型（s3-pro-free）不支持 volume 参数" in result.content[0].text

    result = await adapter._handle_enhance_tool(text="hi", speed=1.2, volume=-3)
    assert result.isError is True
    assert "免费模型（s3-pro-free）不支持 speed、volume 参数" in result.content[0].text


async def test_tool_handler_free_tier_ignores_none_prosody():
    adapter = _make_adapter()
    result = await adapter._handle_enhance_tool(
        text="hi", language="en", speed=None, volume=None
    )
    assert result.isError is False
    assert json.loads(result.content[0].text) == {"text": "hi", "language": "en"}


async def test_tool_handler_paid_tier_keeps_prosody_and_rejects_unknown():
    adapter = _make_adapter(model="s3-pro")
    result = await adapter._handle_enhance_tool(
        text="hi", language="en", speed=1.2, volume=-3
    )
    assert result.isError is False
    assert json.loads(result.content[0].text) == {
        "text": "hi",
        "language": "en",
        "speed": 1.2,
        "volume": -3,
    }

    result = await adapter._handle_enhance_tool(text="hi", junk=1)
    assert result.isError is True
    text = result.content[0].text
    assert "不支持的参数：junk" in text
    assert "可用字段：text、language、speed、volume" in text


def test_validate_accepts_empty():
    adapter = _make_adapter()
    assert adapter.validate_params({}) == (True, "")


def test_validate_rejects_bad_speed_paid_tier():
    adapter = _make_adapter(model="s3-pro")
    assert adapter.validate_params({"speed": 5}) == (False, "speed 必须在 0.5~2.0 之间")
    assert adapter.validate_params({"speed": "1.2"}) == (True, "")
    assert adapter.validate_params({"speed": True}) == (
        False,
        "speed 必须在 0.5~2.0 之间",
    )


def test_validate_free_tier_rejects_prosody_with_field_names():
    adapter = _make_adapter()
    assert adapter.validate_params({"speed": 1.2}) == (
        False,
        "免费模型（s3-pro-free）不支持 speed 参数",
    )
    assert adapter.validate_params({"volume": -3}) == (
        False,
        "免费模型（s3-pro-free）不支持 volume 参数",
    )
    assert adapter.validate_params({"speed": 1.2, "volume": -3}) == (
        False,
        "免费模型（s3-pro-free）不支持 speed、volume 参数",
    )
    assert adapter.validate_params({"speed": None, "volume": None}) == (True, "")
    assert adapter.validate_params({"language": "zh-CN"}) == (True, "")


def test_validate_rejects_bad_language():
    adapter = _make_adapter()
    # 官方 TTSRequest.language：maxLength 35，pattern ^[A-Za-z0-9_-]*$
    for valid in ("zh-CN", "es-MX", "ja", "auto", " zh_CN ", ""):
        assert adapter.validate_params({"language": valid}) == (True, "")
    for invalid in (5, "x" * 36, "zh CN", "中文", "zh.CN"):
        ok, message = adapter.validate_params({"language": invalid})
        assert ok is False
        assert "language" in message


def test_sanitize_drops_bad_language():
    adapter = _make_adapter()
    assert adapter.sanitize_params({"text": "hi", "language": " zh-CN "}) == {
        "text": "hi",
        "language": "zh-CN",
    }
    for invalid in ("x" * 36, "zh CN", 5):
        assert adapter.sanitize_params({"text": "hi", "language": invalid}) == {
            "text": "hi"
        }


def test_sanitize_only_allowed_keys_free_tier():
    adapter = _make_adapter()
    out = adapter.sanitize_params(
        {"text": "hi", "speed": 1.2, "volume": -3, "language": "en", "junk": 9}
    )
    assert out == {"text": "hi", "language": "en"}


def test_sanitize_only_allowed_keys_paid_tier():
    adapter = _make_adapter(model="s3-pro")
    out = adapter.sanitize_params(
        {"text": "hi", "speed": 1.2, "volume": -3, "language": "en", "junk": 9}
    )
    assert out == {"text": "hi", "speed": 1.2, "volume": -3, "language": "en"}


def test_config_template():
    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / "_conf_schema.json").read_text(encoding="utf-8"))
    template = schema["providers"]["templates"][KEY]
    items = template["items"]

    assert items["model"]["default"] == "s3-pro-free"
    assert items["model"]["options"] == ["s3-pro", "s3-pro-free"]
    hint = items["model"]["hint"]
    assert "s3-pro-free" in hint
    assert "不支持调节语速/音量" in hint
    assert "s3-pro" in hint
    assert "400" not in hint
    assert items["latency"]["default"] == "balanced"
    assert items["latency"]["options"] == ["balanced", "normal"]
    for absent in (
        "temperature",
        "top_p",
        "repetition_penalty",
        "chunk_length",
        "min_chunk_length",
        "max_new_tokens",
        "condition_on_previous_chunks",
        "early_stop_threshold",
    ):
        assert absent not in items


def test_i18n_template_key_parity():
    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / "_conf_schema.json").read_text(encoding="utf-8"))
    expected = set(schema["providers"]["templates"][KEY]["items"])
    for lang in ("zh-CN", "en-US", "ja-JP", "ru-RU"):
        data = json.loads(
            (root / ".astrbot-plugin" / "i18n" / f"{lang}.json").read_text(
                encoding="utf-8"
            )
        )
        template = data["config"]["providers"]["templates"][KEY]
        assert set(template) - {"name", "hint"} == expected, lang
        hint = template["model"]["hint"]
        assert "s3-pro-free" in hint, lang
        assert "400" not in hint, lang
        assert "s3-pro" in hint, lang


# ---------- 纯逻辑 ----------


def test_http_kwargs_injects_proxy():
    adapter = _make_adapter()
    assert adapter._http_kwargs(60) == {"timeout": 60}
    adapter = _make_adapter(proxy="http://127.0.0.1:7890")
    assert adapter._http_kwargs(30) == {
        "timeout": 30,
        "proxy": "http://127.0.0.1:7890",
    }


def test_model_and_latency_resolution():
    adapter = _make_adapter(model="bogus")
    assert adapter._resolve_model(adapter.entry) == "s3-pro-free"
    # 未知模型回退默认 s3-pro-free，档位判定与实际下发模型保持一致
    assert adapter.is_free_tier() is True
    assert _make_adapter().is_free_tier() is True
    assert _make_adapter(model=" s3-pro-free ").is_free_tier() is True
    assert _make_adapter(model="s3-pro").is_free_tier() is False

    adapter = _make_adapter()
    assert adapter._resolve_latency({"latency": "bogus"}) == "balanced"
    assert adapter._resolve_latency({}) == "balanced"
    # low 官方标注免费档不可用；即使返回 200 也不能证明生效，统一回退 balanced。
    assert adapter._resolve_latency({"latency": "low"}) == "balanced"


# ---------- call_api (mock httpx) ----------


class _FakeResp:
    def __init__(self, content, status=200):
        self._content = content
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            from httpx import HTTPStatusError

            raise HTTPStatusError("err", request=None, response=self)

    @property
    def content(self):
        return self._content

    @property
    def text(self):
        if isinstance(self._content, (bytes, bytearray)):
            return self._content.decode("utf-8", errors="replace")
        return str(self._content)

    def json(self):
        return {"reason": "quota exceeded"}


class _FakeClient:
    def __init__(self, resp):
        self._resp = resp
        self.last_kwargs = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, *a, **k):
        self.last_kwargs = k
        return self._resp


@pytest.mark.asyncio
async def test_call_api_saves_audio(tmp_path, monkeypatch):
    adapter = _make_adapter(
        temperature=0.9,
        top_p=0.8,
        chunk_length=300,
        condition_on_previous_chunks=True,
    )
    entry = dict(adapter.entry, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 2000))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(
        text="你好",
        raw_params={"text": "你好", "speed": 1.2, "volume": -3},
        config=entry,
    )
    assert path and path.endswith(".mp3")
    assert os.path.exists(path)

    headers = fake.last_kwargs["headers"]
    assert headers["Authorization"] == "Bearer test-key"
    assert headers["model"] == "s3-pro-free"

    payload = fake.last_kwargs["json"]
    assert payload["text"] == "你好"
    assert payload["format"] == "mp3"
    assert payload["latency"] == "balanced"
    # 免费档忽略 speed/volume，不写入 prosody
    assert "speed" not in payload["prosody"]
    assert "volume" not in payload["prosody"]
    assert payload["prosody"]["normalize_loudness"] is True
    assert payload["reference_id"] == "voice-abc"
    assert payload["mp3_bitrate"] == 128
    # S3 由服务端固定采样、自动分块
    for absent in (
        "temperature",
        "top_p",
        "repetition_penalty",
        "early_stop_threshold",
        "chunk_length",
        "min_chunk_length",
        "max_new_tokens",
        "condition_on_previous_chunks",
    ):
        assert absent not in payload


@pytest.mark.asyncio
async def test_call_api_paid_model_and_balanced_latency(tmp_path, monkeypatch):
    adapter = _make_adapter(model="s3-pro", latency="balanced")
    entry = dict(adapter.entry, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(
        text="hi",
        raw_params={"text": "hi", "speed": 1.2, "volume": -3},
        config=entry,
    )
    assert path
    assert fake.last_kwargs["headers"]["model"] == "s3-pro"
    payload = fake.last_kwargs["json"]
    assert payload["latency"] == "balanced"
    assert payload["prosody"]["speed"] == 1.2
    assert payload["prosody"]["volume"] == -3


@pytest.mark.asyncio
async def test_call_api_missing_key_returns_empty():
    adapter = FishAudioS3Adapter({"__template_key": KEY})
    path = await adapter.call_api(
        text="hi", raw_params={}, config={"_data_dir": "/tmp/x"}
    )
    assert path == ""


@pytest.mark.asyncio
async def test_call_api_http_error_returns_empty(monkeypatch):
    adapter = _make_adapter()
    entry = dict(ENTRY, _data_dir="/tmp/x")
    fake = _FakeClient(_FakeResp(b"", status=402))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(text="hi", raw_params={}, config=entry)
    assert path == ""


@pytest.mark.asyncio
async def test_call_api_sends_tags_verbatim(tmp_path, monkeypatch):
    adapter = _make_adapter()
    entry = dict(adapter.entry, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(text="[happy] 你好", raw_params={}, config=entry)
    assert path
    assert fake.last_kwargs["json"]["text"] == "[happy] 你好"


@pytest.mark.asyncio
async def test_call_api_opus_uses_opus_bitrate(tmp_path, monkeypatch):
    adapter = _make_adapter()
    entry = dict(adapter.entry, _data_dir=str(tmp_path), format="opus")
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(text="hi", raw_params={}, config=entry)
    assert path and path.endswith(".opus")
    payload = fake.last_kwargs["json"]
    assert "opus_bitrate" in payload
    assert "mp3_bitrate" not in payload


@pytest.mark.asyncio
async def test_call_api_wav_uses_sample_rate(tmp_path, monkeypatch):
    adapter = _make_adapter()
    entry = dict(adapter.entry, _data_dir=str(tmp_path), format="wav")
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(text="hi", raw_params={}, config=entry)
    assert path and path.endswith(".wav")
    payload = fake.last_kwargs["json"]
    assert payload["sample_rate"] == 44100
    assert "mp3_bitrate" not in payload


@pytest.mark.asyncio
async def test_call_api_pronunciation_dictionary(tmp_path, monkeypatch):
    adapter = _make_adapter(
        use_pronunciation_dictionary=True,
        pronunciation_dictionary_id="dict-1",
        pronunciation_dictionary_version="v2",
    )
    entry = dict(adapter.entry, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(text="hi", raw_params={}, config=entry)
    assert path
    assert fake.last_kwargs["json"]["pronunciation_dictionary"] == [
        {"id": "dict-1", "version": "v2"}
    ]


@pytest.mark.asyncio
async def test_call_api_features_list(tmp_path, monkeypatch):
    adapter = _make_adapter(features="quality-guard")
    entry = dict(adapter.entry, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    await adapter.call_api(text="hi", raw_params={}, config=entry)
    assert fake.last_kwargs["json"]["features"] == ["quality-guard"]


@pytest.mark.asyncio
async def test_call_api_language(tmp_path, monkeypatch):
    adapter = _make_adapter()
    entry = dict(adapter.entry, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    await adapter.call_api(
        text="こんにちは", raw_params={"language": "ja"}, config=entry
    )
    assert fake.last_kwargs["json"]["language"] == "ja"
