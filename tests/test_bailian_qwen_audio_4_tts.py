"""百炼 Qwen Audio 4 TTS 适配器单元测试。"""

import base64
import json
from pathlib import Path

import httpx
import pytest

from astrbot_plugin_tts_enhancer.providers import (
    _bailian_speech_synthesizer as bailian_module,
)
from astrbot_plugin_tts_enhancer.providers.bailian_qwen_audio_4_tts import (
    BailianQwenAudio4TTSAdapter,
)

TEMPLATE_KEY = "bailian_qwen_audio_4_tts"


class FakeResponse:
    def __init__(
        self,
        payload: dict,
        status_code: int = 200,
        text: str = "",
        content: bytes = b"",
    ):
        self._payload = payload
        self.status_code = status_code
        self.text = text
        self.content = content

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("fake error", request=None, response=self)


class FakeAsyncClient:
    def __init__(self, post_response, get_response=None):
        self._post_response = post_response
        self._get_response = get_response
        self.post = self._post
        self.get = self._get

    async def _post(self, url, **kwargs):
        self.last_post = {"url": url, **kwargs}
        return self._post_response

    async def _get(self, url, **kwargs):
        return self._get_response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


def _adapter(entry=None):
    return BailianQwenAudio4TTSAdapter(
        {"__template_key": TEMPLATE_KEY, **(entry or {})}
    )


def _data_url(content: bytes = b"voice sample") -> str:
    return "data:audio/wav;base64," + base64.b64encode(content).decode("ascii")


class TestCapabilitiesAndDocs:
    def test_fixed_model_and_disabled_capabilities(self):
        adapter = _adapter()
        assert adapter.MODEL_NAME == "qwen-audio-4-tts"
        assert adapter.SUPPORTS_VOICE_DESIGN is False
        assert adapter.SUPPORTS_CLONE_LANGUAGE_HINTS is False
        assert adapter.SUPPORTS_CLONE_PREPROCESS is False
        assert adapter.SUPPORTS_CLONE_MAX_PROMPT_AUDIO_LENGTH is False

    def test_docs_loaded_without_design_docs(self):
        adapter = _adapter()
        assert "Qwen-Audio-4-TTS" in adapter.docs_content
        assert adapter.design_docs_content == ""
        assert (
            adapter.get_docs_for_voice("qwen-audio-4-tts-vd-x-y")
            == adapter.docs_content
        )

    def test_language_codes_cover_dialects_and_accents(self):
        langs = _adapter().VALID_LANGS
        for code in (
            "zh",
            "en",
            "zh-sh",
            "zh-yue",
            "zh-cmn-tw",
            "zh-cmn-abc",
            "en-us",
            "en-gb",
            "crs",
        ):
            assert code in langs
        assert len(langs) == len(set(langs)) == 178


class TestToolSchemaAndParams:
    def test_tool_schema_exposes_duration_and_v4_languages(self):
        adapter = _adapter()
        schema = adapter.get_tool_schema().parameters
        props = schema["properties"]
        assert "duration" in props
        assert props["duration"]["type"] == "number"
        assert props["duration"]["minimum"] == 0
        assert props["duration"]["maximum"] == 60
        assert set(props["language_hints"]["items"]["enum"]) == set(adapter.VALID_LANGS)
        assert "zh-sh" in props["language_hints"]["items"]["enum"]
        assert adapter.tool_extra_fields() == frozenset(set(props) - {"text"})
        assert schema["required"] == ["text"]

    def test_instruction_description_forbids_language(self):
        desc = (
            _adapter()
            .get_tool_schema()
            .parameters["properties"]["instruction"]["description"]
        )
        assert "不要在其中指定语种或方言" in desc
        assert "100" in desc

    @pytest.mark.parametrize("duration", [0, 0.0, 0.5, 5, 60, "5.0"])
    def test_validate_duration_accepted(self, duration):
        assert _adapter().validate_params({"duration": duration})[0] is True

    @pytest.mark.parametrize("duration", [-0.1, 60.1, "abc", True])
    def test_validate_duration_rejected(self, duration):
        ok, msg = _adapter().validate_params({"duration": duration})
        assert ok is False
        assert "duration" in msg

    def test_sanitize_duration_omits_zero(self):
        adapter = _adapter()
        assert "duration" not in adapter.sanitize_params({"text": "hi", "duration": 0})
        out = adapter.sanitize_params({"text": "hi", "duration": "5.5"})
        assert out["duration"] == 5.5
        out = adapter.sanitize_params({"text": "hi", "duration": 61})
        assert "duration" not in out

    def test_validate_language_hints_uses_v4_list(self):
        adapter = _adapter()
        assert adapter.validate_params({"language_hints": ["zh-sh"]})[0] is True
        assert adapter.validate_params({"language_hints": ["klingon"]})[0] is False

    def test_sanitize_language_hints_keeps_first_only(self):
        out = _adapter().sanitize_params(
            {"text": "hi", "language_hints": ["zh-sh", "en"]}
        )
        assert out["language_hints"] == ["zh-sh"]


class TestCallApiPayload:
    @staticmethod
    def _install(monkeypatch, post_payload=None, audio_content=b"fake-audio"):
        post_response = FakeResponse(
            post_payload
            or {"output": {"audio": {"url": "https://example.test/audio.wav"}}}
        )
        get_response = FakeResponse({}, content=audio_content)
        client = FakeAsyncClient(post_response, get_response)
        monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: client)
        monkeypatch.setattr(
            bailian_module, "save_audio_bytes", lambda *a, **k: "/tmp/out.wav"
        )
        return client

    @staticmethod
    def _config(**overrides):
        config = {
            "api_key": "sk-test",
            "workspace_id": "workspace-test",
            "voice": "longanhuan_v4",
            "model": "flash",
            "format": "wav",
            "sample_rate": 24000,
            "_data_dir": "/tmp/tts-enhancer-test",
        }
        config.update(overrides)
        return config

    async def test_fixed_model_and_duration_forwarded(self, monkeypatch):
        client = self._install(monkeypatch)
        result = await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好", "duration": 5.5},
            config=self._config(),
        )
        assert result == "/tmp/out.wav"
        payload = client.last_post["json"]
        assert payload["model"] == "qwen-audio-4-tts"
        assert payload["input"]["duration"] == 5.5
        assert "enable_llm_tn" not in payload["input"]

    async def test_duration_zero_omitted(self, monkeypatch):
        client = self._install(monkeypatch)
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好", "duration": 0},
            config=self._config(),
        )
        assert "duration" not in client.last_post["json"]["input"]

    async def test_enable_llm_tn_false_forwarded(self, monkeypatch):
        client = self._install(monkeypatch)
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(enable_llm_tn=False),
        )
        assert client.last_post["json"]["input"]["enable_llm_tn"] is False

    async def test_cloned_voice_similarity_with_speaker_prosody(self, monkeypatch):
        client = self._install(monkeypatch)
        voice = "qwen-audio-4-tts-prefixa-abc123"
        prosody = "qwen-audio-4-tts-prefixb-def456"
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(
                voice=voice,
                speech_mode="similarity",
                speaker_prosody=prosody,
            ),
        )
        payload_input = client.last_post["json"]["input"]
        assert "speaker_timbre" not in payload_input
        assert payload_input["speaker_prosody"] == prosody
        assert payload_input["speech_mode"] == "similarity"

    async def test_system_voice_ignores_similarity_and_prosody(self, monkeypatch):
        client = self._install(monkeypatch)
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(
                voice="longanhuan_v4",
                speech_mode="similarity",
                speaker_prosody="qwen-audio-4-tts-prefixb-def456",
            ),
        )
        payload_input = client.last_post["json"]["input"]
        assert "speech_mode" not in payload_input
        assert "speaker_timbre" not in payload_input
        assert "speaker_prosody" not in payload_input

    async def test_speaker_prosody_sent_in_prosody_mode(self, monkeypatch):
        client = self._install(monkeypatch)
        prosody = "qwen-audio-4-tts-prefixb-def456"
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(
                voice="qwen-audio-4-tts-prefixa-abc123",
                speech_mode="prosody",
                speaker_prosody=prosody,
            ),
        )
        payload_input = client.last_post["json"]["input"]
        assert "speech_mode" not in payload_input
        assert payload_input["speaker_prosody"] == prosody
        assert "speaker_timbre" not in payload_input

    async def test_system_voice_ignores_speaker_prosody_in_default_mode(
        self, monkeypatch
    ):
        client = self._install(monkeypatch)
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(
                voice="longanhuan_v4",
                speaker_prosody="qwen-audio-4-tts-prefixb-def456",
            ),
        )
        assert "speaker_prosody" not in client.last_post["json"]["input"]

    async def test_explicit_speaker_timbre_with_similarity(self, monkeypatch):
        client = self._install(monkeypatch)
        voice = "qwen-audio-4-tts-prefixa-abc123"
        timbre = "qwen-audio-4-tts-prefixb-def456"
        prosody = "qwen-audio-4-tts-prefixc-ghi789"
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(
                voice=voice,
                speech_mode="similarity",
                speaker_timbre=timbre,
                speaker_prosody=prosody,
            ),
        )
        payload_input = client.last_post["json"]["input"]
        assert payload_input["speaker_timbre"] == timbre
        assert payload_input["speaker_prosody"] == prosody
        assert payload_input["speech_mode"] == "similarity"

    async def test_explicit_speaker_timbre_sent_in_prosody_mode(self, monkeypatch):
        client = self._install(monkeypatch)
        timbre = "qwen-audio-4-tts-prefixb-def456"
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(
                voice="qwen-audio-4-tts-prefixa-abc123",
                speech_mode="prosody",
                speaker_timbre=timbre,
            ),
        )
        payload_input = client.last_post["json"]["input"]
        assert payload_input["speaker_timbre"] == timbre
        assert "speech_mode" not in payload_input

    async def test_system_voice_ignores_speaker_timbre(self, monkeypatch):
        client = self._install(monkeypatch)
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(
                voice="longanhuan_v4",
                speaker_timbre="qwen-audio-4-tts-prefixb-def456",
            ),
        )
        assert "speaker_timbre" not in client.last_post["json"]["input"]

    async def test_duration_comes_only_from_tool_params(self, monkeypatch):
        client = self._install(monkeypatch)
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(duration=8.5),
        )
        assert "duration" not in client.last_post["json"]["input"]

    async def test_opus_bit_rate_payload(self, monkeypatch):
        client = self._install(monkeypatch)
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(format="opus", sample_rate=48000, bit_rate=128),
        )
        assert client.last_post["json"]["input"]["bit_rate"] == 128

        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(format="opus", sample_rate=48000),
        )
        assert client.last_post["json"]["input"]["bit_rate"] == 32

        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(format="opus", sample_rate=48000, bit_rate=999),
        )
        assert client.last_post["json"]["input"]["bit_rate"] == 32

    async def test_wav_omits_bit_rate(self, monkeypatch):
        client = self._install(monkeypatch)
        await _adapter().call_api(
            text="你好",
            raw_params={"text": "你好"},
            config=self._config(format="wav"),
        )
        assert "bit_rate" not in client.last_post["json"]["input"]


class TestCreateVoice:
    @staticmethod
    def _install(monkeypatch, payload=None):
        client_recorder = {}

        class RecorderClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, **kwargs):
                client_recorder["url"] = url
                client_recorder["json"] = kwargs.get("json")
                return FakeResponse(
                    payload
                    or {
                        "output": {
                            "voice_id": "qwen-audio-4-tts-sample-123456",
                            "status": "OK",
                        }
                    }
                )

        monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: RecorderClient())
        return client_recorder

    async def test_clone_uses_fixed_model_and_omits_disabled_fields(self, monkeypatch):
        rec = self._install(monkeypatch)
        adapter = _adapter({"workspace_id": "workspace-test", "api_key": "sk-test"})
        result = await adapter.create_voice(
            {
                "mode": "clone",
                "audio_data_url": _data_url(),
                "prefix": "sample",
                "language_hints": ["zh"],
                "enable_preprocess": True,
                "max_prompt_audio_length": 10.0,
                "enable_volume_normalization": True,
            }
        )
        assert result["voice_id"] == "qwen-audio-4-tts-sample-123456"
        payload_input = rec["json"]["input"]
        assert payload_input["target_model"] == "qwen-audio-4-tts"
        assert payload_input["enable_volume_normalization"] == "true"
        assert "language_hints" not in payload_input
        assert "enable_preprocess" not in payload_input
        assert "max_prompt_audio_length" not in payload_input

    async def test_design_mode_rejected(self):
        adapter = _adapter({"workspace_id": "workspace-test", "api_key": "sk-test"})
        with pytest.raises(ValueError, match="不支持声音设计"):
            await adapter.create_voice(
                {
                    "mode": "design",
                    "voice_prompt": "温柔女声",
                    "preview_text": "预览文本",
                    "prefix": "design",
                }
            )

    async def test_list_voice_filters_qwen4_ids(self, monkeypatch):
        rec = self._install(
            monkeypatch,
            {
                "output": {
                    "voice_list": [
                        {
                            "voice_id": "qwen-audio-4-tts-abc-111",
                            "gmt_create": "2026-01-01",
                            "gmt_modified": "2026-01-01",
                            "status": "OK",
                        },
                        {
                            "voice_id": "qwen-audio-3.1-tts-flash-abc-222",
                            "gmt_create": "2026-01-01",
                            "gmt_modified": "2026-01-01",
                            "status": "OK",
                        },
                    ]
                }
            },
        )
        adapter = _adapter({"workspace_id": "workspace-test", "api_key": "sk-test"})
        result = await adapter.list_voice()
        assert [item["voice_id"] for item in result["items"]] == [
            "qwen-audio-4-tts-abc-111"
        ]
        assert rec["json"]["input"]["action"] == "list_voice"


class TestConfSchemaAndFiles:
    @staticmethod
    def _items(template: str) -> dict:
        schema = json.loads(Path("_conf_schema.json").read_text(encoding="utf-8"))
        return schema["providers"]["templates"][template]["items"]

    def test_schema_has_no_model_selector_and_has_qwen4_options(self):
        items = self._items(TEMPLATE_KEY)
        schema = json.loads(Path("_conf_schema.json").read_text(encoding="utf-8"))
        template = schema["providers"]["templates"][TEMPLATE_KEY]
        assert template["name"] == "百炼 Qwen Audio 4 TTS"
        assert items["display_name"]["default"] == "Qwen Audio 4 TTS"
        assert "model" not in items
        assert items["voice"]["default"] == "longanhuan_v4"
        assert items["enable_llm_tn"]["default"] is True
        assert items["speech_mode"]["options"] == ["prosody", "similarity"]
        assert items["speaker_timbre"]["default"] == ""
        assert "可选" in items["speaker_timbre"]["hint"]
        assert "复刻音色" in items["speaker_timbre"]["hint"]
        assert items["speaker_prosody"]["default"] == ""
        assert "可选" in items["speaker_prosody"]["hint"]
        assert "similarity" not in items["speaker_prosody"]["hint"]
        assert "duration" not in items
        assert items["bit_rate"]["default"] == 32
        assert items["bit_rate"]["condition"] == {"format": "opus"}
        assert "OPUS" not in items["bit_rate"]["hint"]

    def test_frontend_component_and_app_mapping_exist(self):
        root = Path(__file__).parents[1]
        comp = (
            root / "pages/tts_studio/components/bailian_qwen_audio_4_tts.js"
        ).read_text(encoding="utf-8")
        assert "supportsVoiceDesign: false" in comp
        assert "cloneLanguageHints: false" in comp
        assert "clonePreprocess: false" in comp
        assert "cloneMaxPromptAudioLength: false" in comp
        assert "availableModels: ['qwen-audio-4-tts']" in comp
        app = (root / "pages/tts_studio/app.js").read_text(encoding="utf-8")
        assert "bailian_qwen_audio_4_tts" in app
