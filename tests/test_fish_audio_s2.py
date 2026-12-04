"""Fish Audio (S2) TTS 适配器离线测试（不依赖网络）。

验证：自动发现、文档齐备、工具契约、参数清洗、prosody 构造，
以及 call_api 在 httpx 被 mock 时的行为（含发音词典、格式相关编码参数）。
"""

import json
import os
from pathlib import Path

import pytest
from astrbot_plugin_tts_enhancer.providers import ProviderFactory
from astrbot_plugin_tts_enhancer.providers.base import TTSProviderAdapter
from astrbot_plugin_tts_enhancer.providers.fish_audio_s2 import (
    FishAudioS2Adapter,
)
from astrbot_plugin_tts_enhancer.providers.fish_audio_s2 import (
    logger as fish_logger,
)
from astrbot_plugin_tts_enhancer.providers.utils.http import extract_error_message

KEY = "fish_audio_s2"
ENTRY = {"__template_key": KEY, "api_key": "test-key", "reference_id": "voice-abc"}


def _make_adapter(**overrides):
    entry = dict(ENTRY, **overrides)
    return FishAudioS2Adapter(entry)


# ---------- 发现与契约 ----------


def test_discovery():
    ProviderFactory._discover_adapters()
    assert KEY in ProviderFactory._adapters
    assert issubclass(ProviderFactory._adapters[KEY], TTSProviderAdapter)
    assert ProviderFactory._adapters[KEY].__name__ == "FishAudioS2Adapter"


def test_docs_loaded():
    adapter = _make_adapter()
    assert adapter.docs_content.strip(), "缺少能力文档 docs/fish_audio_s2.md"
    assert "不限于固定标签集" in adapter.docs_content
    assert "-20~20" not in adapter.docs_content
    assert "≤35" not in adapter.docs_content


def test_tool_schema_contract():
    adapter = _make_adapter()
    tool = adapter.get_tool_schema()
    assert tool is not None
    assert tool.name == "tts_enhance"
    assert "text" in tool.parameters["properties"]
    assert "text" in tool.parameters["required"]
    assert "[warm and happy]" in tool.description
    assert "[break]" in tool.description
    assert "官方参考标签枚举" in tool.description
    for marker in ("[sarcastic]", "[resigned]", "[clear throat]", "[long-break]"):
        assert marker in tool.description
    assert "-20~20" not in tool.description
    assert "裁剪" not in tool.description
    assert "≤35" not in tool.description
    volume_description = tool.parameters["properties"]["volume"]["description"]
    language_description = tool.parameters["properties"]["language"]["description"]
    assert "-20~20" not in volume_description
    assert "裁剪" not in volume_description
    assert "≤35" not in language_description


def test_system_prompt_nonempty():
    adapter = _make_adapter()
    prompt = adapter.get_subagent_system_prompt()
    assert prompt.strip()
    assert "[long-break]" in prompt
    assert "裁剪" not in prompt
    assert "≤35" not in prompt


def test_validate_accepts_empty():
    adapter = _make_adapter()
    assert adapter.validate_params({}) == (True, "")


def test_validate_rejects_bad_speed():
    adapter = _make_adapter()
    assert adapter.validate_params({"speed": 5}) == (False, "speed 必须在 0.5~2.0 之间")
    assert adapter.validate_params({"speed": 1.0}) == (True, "")


def test_validate_rejects_bad_language():
    adapter = _make_adapter()
    for valid in ("zh-CN", "ja", "auto", " zh_CN ", ""):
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
    assert adapter.sanitize_params({"text": "hi", "language": "zh CN"}) == {
        "text": "hi"
    }


def test_language_notes_pure_japanese():
    adapter = _make_adapter()
    language_description = adapter.get_tool_schema().parameters["properties"][
        "language"
    ]["description"]
    assert "纯日文" in language_description
    assert "ja" in language_description
    assert "纯日文" in adapter.get_subagent_system_prompt()
    assert "纯日文" in adapter.docs_content


def test_sanitize_only_allowed_keys():
    adapter = _make_adapter()
    out = adapter.sanitize_params(
        {"text": "hi", "speed": 1.2, "volume": -3, "language": "en", "junk": 9}
    )
    assert out == {"text": "hi", "speed": 1.2, "volume": -3, "language": "en"}


def test_sanitize_drops_out_of_range_speed():
    adapter = _make_adapter()
    out = adapter.sanitize_params({"text": "hi", "speed": 9})
    assert out == {"text": "hi"}


def test_config_template_has_no_free_tier():
    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / "_conf_schema.json").read_text(encoding="utf-8"))
    model = schema["providers"]["templates"]["fish_audio_s2"]["items"]["model"]
    assert model["default"] == "s2.1-pro"
    assert model["options"] == ["s2.1-pro", "s2-pro"]


# ---------- 纯逻辑 ----------


def test_http_kwargs_injects_proxy():
    adapter = _make_adapter()
    assert adapter._http_kwargs(60) == {"timeout": 60}
    adapter = _make_adapter(proxy="http://127.0.0.1:7890")
    assert adapter._http_kwargs(30) == {"timeout": 30, "proxy": "http://127.0.0.1:7890"}
    adapter = _make_adapter(proxy="   ")
    assert adapter._http_kwargs(10) == {"timeout": 10}


@pytest.mark.asyncio
async def test_model_fallback_for_unknown(tmp_path, monkeypatch):
    # 未知模型应回退到默认的 s2.1-pro
    adapter = _make_adapter(model="bogus")
    entry = dict(adapter.entry, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(text="hi", raw_params={}, config=entry)
    assert path
    assert fake.last_kwargs["headers"]["model"] == "s2.1-pro"


@pytest.mark.asyncio
async def test_retired_free_model_rejected(monkeypatch):
    # s2.1-pro-free 已下线：必须显式失败，不能静默回退到付费模型
    adapter = _make_adapter(model="s2.1-pro-free")
    entry = dict(adapter.entry, _data_dir="/tmp/x")
    called = {"post": False}

    class _RecordingClient(_FakeClient):
        async def post(self, *a, **k):
            called["post"] = True
            return await super().post(*a, **k)

    fake = _RecordingClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(text="hi", raw_params={}, config=entry)
    assert path == ""
    assert called["post"] is False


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
        return {"message": "boom", "reason": "test"}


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
    adapter = _make_adapter()
    entry = dict(ENTRY, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 2000))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(
        text="你好", raw_params={"text": "你好", "speed": 1.2}, config=entry
    )
    assert path and path.endswith(".mp3")
    assert os.path.exists(path)
    # 校验 model 头与 Bearer 鉴权
    headers = fake.last_kwargs["headers"]
    assert headers["Authorization"] == "Bearer test-key"
    assert headers["model"] == "s2.1-pro"
    # 校验 prosody / speed 进入请求体
    payload = fake.last_kwargs["json"]
    assert payload["text"] == "你好"
    assert payload["format"] == "mp3"
    assert payload["prosody"]["speed"] == 1.2
    assert payload["prosody"]["normalize_loudness"] is True
    assert payload["reference_id"] == "voice-abc"
    assert payload["mp3_bitrate"] == 128


@pytest.mark.asyncio
async def test_call_api_missing_key_returns_empty():
    adapter = FishAudioS2Adapter({"__template_key": KEY})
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
    payload = fake.last_kwargs["json"]
    assert payload["pronunciation_dictionary"] == [{"id": "dict-1", "version": "v2"}]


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
async def test_call_api_preserves_volume(tmp_path, monkeypatch):
    adapter = _make_adapter()
    entry = dict(ENTRY, _data_dir=str(tmp_path))
    fake = _FakeClient(_FakeResp(b"\x00\x01" * 100))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    await adapter.call_api(
        text="hi", raw_params={"text": "hi", "volume": 30}, config=entry
    )
    assert fake.last_kwargs["json"]["prosody"]["volume"] == 30.0
    await adapter.call_api(
        text="hi", raw_params={"text": "hi", "volume": -50}, config=entry
    )
    assert fake.last_kwargs["json"]["prosody"]["volume"] == -50.0


@pytest.mark.asyncio
async def test_call_api_http_error_surfaces_reason(monkeypatch):
    # Fish Audio 用 reason 字段返回错误（如 402 quota exceeded），
    # 日志必须保留原始原因，而不是只剩 "Client error '402 Payment Required'"
    adapter = _make_adapter()
    entry = dict(ENTRY, _data_dir="/tmp/x")
    captured = {}

    class _ReasonResp(_FakeResp):
        def json(self):
            return {"reason": "quota exceeded"}

    monkeypatch.setattr(
        fish_logger, "error", lambda m, *a, **k: captured.setdefault("msg", m)
    )
    fake = _FakeClient(_ReasonResp(b"", status=402))
    monkeypatch.setattr(
        "astrbot_plugin_tts_enhancer.providers._fish_audio.httpx.AsyncClient",
        lambda *a, **k: fake,
    )
    path = await adapter.call_api(text="hi", raw_params={}, config=entry)
    assert path == ""
    assert "quota exceeded" in captured["msg"]


def test_extract_error_message_reason():
    # 仅 reason 字段时也能提取
    assert extract_error_message({"reason": "quota exceeded"}) == "quota exceeded"
    # message 优先级高于 reason
    assert extract_error_message({"message": "bad", "reason": "quota"}) == "bad"
    # 无已知字段时回退到原始响应体
    assert extract_error_message({}, "raw body text") == "raw body text"
    assert extract_error_message({"detail": "x"}, "raw") == "x"
