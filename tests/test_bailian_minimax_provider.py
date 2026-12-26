"""百炼 MiniMax Speech 2.8 参数校验与清洗测试（不依赖网络）。

覆盖：字符串数字经 `_as_float` 归一、非法值/bool/None 拒绝、
sanitize 输出为数值而非字符串。
"""

import pytest

from astrbot_plugin_tts_enhancer.providers.bailian_minimax_speech_2_8 import (
    BailianMinimaxSpeech2_8Adapter,
)

TEMPLATE_KEY = "bailian_minimax_speech_2_8"


@pytest.fixture
def adapter():
    return BailianMinimaxSpeech2_8Adapter({"__template_key": TEMPLATE_KEY})


def test_validate_coerces_string_numbers(adapter):
    assert adapter.validate_params({"speed": "1.2", "vol": "2", "pitch": "-3"}) == (
        True,
        "",
    )
    assert adapter.validate_params({"speed": " 1.5 "}) == (True, "")


@pytest.mark.parametrize(
    "params, expected_msg",
    [
        ({"speed": "5"}, "speed 必须在 0.5~2.0 之间，当前 5"),
        ({"vol": "-1"}, "vol 必须在 0~10 之间，当前 -1"),
        ({"pitch": "13"}, "pitch 必须在 -12~12 之间，当前 13"),
    ],
)
def test_validate_rejects_out_of_range_strings(adapter, params, expected_msg):
    assert adapter.validate_params(params) == (False, expected_msg)


@pytest.mark.parametrize(
    "params",
    [
        {"speed": True},
        {"speed": "abc"},
        {"vol": False},
        {"pitch": "bogus"},
        {"emotion": "bogus"},
        {"language_boost": "Klingon"},
        {"latex_read": "yes"},
    ],
)
def test_validate_rejects_invalid_types_and_values(adapter, params):
    ok, msg = adapter.validate_params(params)
    assert ok is False
    assert msg


def test_validate_treats_none_as_absent(adapter):
    assert adapter.validate_params(
        {
            "speed": None,
            "vol": None,
            "pitch": None,
            "emotion": None,
            "language_boost": None,
            "latex_read": None,
        }
    ) == (True, "")


def test_sanitize_skips_none_values(adapter):
    out = adapter.sanitize_params(
        {
            "text": "hi",
            "speed": None,
            "vol": None,
            "pitch": None,
            "emotion": None,
            "latex_read": None,
        }
    )
    assert out == {"text": "hi"}


def test_sanitize_coerces_string_numbers(adapter):
    out = adapter.sanitize_params(
        {"text": "hi", "speed": "1.5", "vol": "2", "pitch": "-3"}
    )
    assert out == {"text": "hi", "speed": 1.5, "vol": 2.0, "pitch": -3.0}


def test_sanitize_drops_invalid_numbers(adapter):
    out = adapter.sanitize_params(
        {"text": "hi", "speed": "5", "vol": 99, "pitch": True, "emotion": "bogus"}
    )
    assert out == {"text": "hi"}


def test_sanitize_keeps_valid_string_enums(adapter):
    out = adapter.sanitize_params(
        {"text": "hi", "emotion": "happy", "language_boost": "auto"}
    )
    assert out == {"text": "hi", "emotion": "happy", "language_boost": "auto"}
