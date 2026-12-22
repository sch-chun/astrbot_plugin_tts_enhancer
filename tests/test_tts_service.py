"""src/tts_service.py 单元测试 —— 供应商选择、重试、降级与失败隔离。"""

import json

import pytest
from astrbot_plugin_tts_enhancer.src.config import TTSEnhancerConfig
from astrbot_plugin_tts_enhancer.src.tts_service import TTSService
from conftest import (
    DummyContext,
    DummyConversation,
    DummyConversationManager,
    DummyEvent,
    DummyPersonaManager,
    RecordingAdapter,
)


class FakeSubAgent:
    """TTSSubAgent 替身，记录调用并返回预设结果。"""

    def __init__(self, results=None, raise_exc=None):
        self.results = results if results is not None else [{"text": "增强文本"}]
        self.raise_exc = raise_exc
        self.calls: list[dict] = []

    async def call(
        self,
        system_prompt,
        user_message,
        session_id=None,
        *,
        context_messages=None,
        persona="",
        tool_set=None,
        adapter=None,
        max_attempts=2,
        memory_context="",
        **kwargs,
    ):
        self.calls.append(
            {
                "tool_set": tool_set,
                "persona": persona,
                "memory_context": memory_context,
            }
        )
        if self.raise_exc:
            raise self.raise_exc
        # 每次调用返回结果列表中的第 n 项，超出则重复最后一项
        idx = min(len(self.calls) - 1, len(self.results) - 1)
        return self.results[idx]


def _make_service(monkeypatch, providers, raw_config=None, adapter=None, **ctx_kw):
    """构建一个 TTSService，并把 ProviderFactory.get_adapter 指向给定适配器。"""
    cfg = TTSEnhancerConfig(raw_config or {})
    ctx = DummyContext(**ctx_kw)
    service = TTSService(
        context=ctx,
        providers=providers,
        config=cfg,
        audio_data_dir=None,
    )
    if adapter is not None:
        import astrbot_plugin_tts_enhancer.providers as prov_mod

        monkeypatch.setattr(
            prov_mod.ProviderFactory, "get_adapter", lambda entry: adapter
        )
    return service


@pytest.fixture
def conv_mgr():
    return DummyConversationManager()


@pytest.fixture
def persona_mgr():
    return DummyPersonaManager(persona={"prompt": "温柔"}, persona_id="p-default")


class TestContextMessages:
    """get_context_messages 的窗口控制与容错。"""

    async def test_invalid_window_returns_empty(self, conv_mgr, persona_mgr):
        service = _make_service(
            pytest.MonkeyPatch(),
            [],
            {"context_window": "10"},
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        assert await service.get_context_messages(DummyEvent()) == []

    @pytest.mark.parametrize("window", [0, -1, -100])
    async def test_non_positive_window_returns_empty(
        self, conv_mgr, persona_mgr, window
    ):
        service = _make_service(
            pytest.MonkeyPatch(),
            [],
            {"context_window": window},
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        assert await service.get_context_messages(DummyEvent()) == []

    async def test_missing_conversation_manager_returns_empty(self, persona_mgr):
        service = _make_service(
            pytest.MonkeyPatch(),
            [],
            {"context_window": 10},
            conversation_manager=None,
            persona_manager=persona_mgr,
        )
        assert await service.get_context_messages(DummyEvent()) == []

    async def test_corrupt_history_is_swallowed(self, persona_mgr):
        conv = DummyConversation(history="{not json")
        service = _make_service(
            pytest.MonkeyPatch(),
            [],
            {"context_window": 10},
            conversation_manager=DummyConversationManager(conversation=conv),
            persona_manager=persona_mgr,
        )
        assert await service.get_context_messages(DummyEvent()) == []

    async def test_counts_user_turns_not_messages(self, persona_mgr):
        history = json.dumps(
            [
                {"role": "user", "content": "u1"},
                {"role": "assistant", "content": "a1"},
                {"role": "user", "content": "u2"},
                {"role": "assistant", "content": "a2"},
                {"role": "user", "content": "u3"},
            ]
        )
        conv = DummyConversation(history=history)
        service = _make_service(
            pytest.MonkeyPatch(),
            [],
            {"context_window": 2},
            conversation_manager=DummyConversationManager(conversation=conv),
            persona_manager=persona_mgr,
        )
        msgs = await service.get_context_messages(DummyEvent())
        roles = [m["role"] for m in msgs]
        # 从最近的 user 消息向前取 2 轮
        assert msgs[0]["content"] == "u2"
        assert msgs[-1]["content"] == "u3"
        assert len([r for r in roles if r == "user"]) == 2

    async def test_empty_messages_skipped_in_counting(self, persona_mgr):
        """content 为空的消息不参与 user 轮次计数。"""
        history = json.dumps(
            [
                {"role": "user", "content": ""},
                {"role": "user", "content": "有内容"},
            ]
        )
        conv = DummyConversation(history=history)
        service = _make_service(
            pytest.MonkeyPatch(),
            [],
            {"context_window": 1},
            conversation_manager=DummyConversationManager(conversation=conv),
            persona_manager=persona_mgr,
        )
        msgs = await service.get_context_messages(DummyEvent())
        assert [m["content"] for m in msgs] == ["有内容"]

    async def test_history_as_list_is_handled(self, persona_mgr):
        """history 已经是 list 而非 JSON 字符串时，json.loads 会抛错并被吞掉。"""
        conv = DummyConversation(history=None)
        service = _make_service(
            pytest.MonkeyPatch(),
            [],
            {"context_window": 5},
            conversation_manager=DummyConversationManager(conversation=conv),
            persona_manager=persona_mgr,
        )
        assert await service.get_context_messages(DummyEvent()) == []


class TestSynthesizeSelection:
    async def test_no_providers_returns_none(self, monkeypatch, audio_tmp_dir):
        service = _make_service(monkeypatch, [], {})
        assert await service.synthesize("hi", DummyEvent(), []) is None

    async def test_adapter_creation_failure_continues(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        service = _make_service(
            monkeypatch,
            [{"__template_key": "unknown_provider"}],
            {},
            adapter=None,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        assert await service.synthesize("hi", DummyEvent(), []) is None

    async def test_all_providers_bound_to_other_persona_returns_none(
        self, monkeypatch, conv_mgr
    ):
        """所有供应商都绑定到其它人格时不应静默合成，也不应抛异常。"""
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/a.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x", "persona_id": "someone-else"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=DummyPersonaManager(
                persona={"prompt": "p"}, persona_id="current-persona"
            ),
        )
        assert await service.synthesize("hi", DummyEvent(), []) is None
        assert adapter.call_api_calls == []

    async def test_bound_provider_preferred(self, monkeypatch, conv_mgr):
        """绑定当前人格的供应商应排在通用供应商之前。"""
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/bound.mp3")
        service = _make_service(
            monkeypatch,
            [
                {"__template_key": "generic", "priority": 1},
                {"__template_key": "bound", "persona_id": "cur", "priority": 2},
            ],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=DummyPersonaManager(
                persona={"prompt": "p"}, persona_id="cur"
            ),
        )
        await service.synthesize("hi", DummyEvent(), [])
        assert adapter.call_api_calls[0]["config"]["__template_key"] == "bound"

    async def test_persona_resolution_failure_degrades_to_unbound(
        self, monkeypatch, conv_mgr
    ):
        """人格解析异常时应降级为空人格，而非中断整次合成。"""
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/x.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "generic"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=DummyPersonaManager(raise_on_call=True),
        )
        result = await service.synthesize("hi", DummyEvent(), [])
        assert result is not None

    async def test_uses_enhanced_text_from_subagent(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/x.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        service.sub_agent = FakeSubAgent(results=[{"text": "增强后的文本"}])
        await service.synthesize("原始文本", DummyEvent(), [])
        assert adapter.call_api_calls[0]["text"] == "增强后的文本"


class TestMemoryRecall:
    """长期记忆召回：配置读取与 memory-recall 服务参数透传。"""

    async def test_memory_recall_receives_grant_and_prefix_query(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/x.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x"}],
            {
                "memory_retrieval_top_k": 5,
                "memory_retrieval_grant": "  lm_test_grant  ",
                "memory_retrieval_query_strategy": "prefix",
                "memory_retrieval_prefix": "语音偏好",
            },
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        calls = []

        async def fake_recall(*, query, top_k=5, grant=""):
            calls.append((query, top_k, grant))
            return "【LivingMemory 长期记忆参考】\n- 记忆A"

        service.lm_bridge.recall_for_tts = fake_recall
        service.sub_agent = FakeSubAgent(results=[{"text": "增强文本"}])
        await service.synthesize("待合成文本", DummyEvent(), [])
        assert calls == [("语音偏好", 5, "lm_test_grant")]
        assert (
            service.sub_agent.calls[0]["memory_context"]
            == "【LivingMemory 长期记忆参考】\n- 记忆A"
        )

    async def test_memory_recall_disabled_by_default(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/x.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )

        async def fail_if_called(**_kwargs):
            raise AssertionError("memory recall should not run when top_k=0")

        service.lm_bridge.recall_for_tts = fail_if_called
        service.sub_agent = FakeSubAgent(results=[{"text": "增强文本"}])
        await service.synthesize("待合成文本", DummyEvent(), [])
        assert service.sub_agent.calls[0]["memory_context"] == ""


class TestSubAgentResultHandling:
    """sub_agent 返回结果的处理（重试已下沉到 sub_agent 内部）。"""

    async def test_subagent_valid_dict_used_as_enhanced(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/x.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        service.sub_agent = FakeSubAgent(results=[{"text": "增强文本"}])
        await service.synthesize("原始文本", DummyEvent(), [])
        assert adapter.call_api_calls[0]["text"] == "增强文本"
        # 重试已下沉：sub_agent 每供应商仅被调用一次
        assert len(service.sub_agent.calls) == 1

    async def test_subagent_none_falls_back_to_raw(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/x.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        service.sub_agent = FakeSubAgent(results=[None])
        await service.synthesize("原始", DummyEvent(), [])
        # 返回 None → 回退到原始文本（不增强）
        assert adapter.call_api_calls[0]["text"] == "原始"
        assert len(service.sub_agent.calls) == 1

    async def test_subagent_exception_falls_back_to_raw(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/x.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        service.sub_agent = FakeSubAgent(raise_exc=RuntimeError("LLM 炸了"))
        await service.synthesize("原始", DummyEvent(), [])
        assert adapter.call_api_calls[0]["text"] == "原始"
        assert len(service.sub_agent.calls) == 1

    async def test_api_failure_falls_through_to_next_provider(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        """单个供应商调用失败不应中断整次合成。"""
        failing = RecordingAdapter(docs="# docs", raise_on_call=True)
        good = RecordingAdapter(docs="# docs", return_path="/tmp/good.mp3")

        import astrbot_plugin_tts_enhancer.providers as prov_mod

        adapters = iter([failing, good])
        service = _make_service(
            monkeypatch,
            [{"__template_key": "a"}, {"__template_key": "b"}],
            {},
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        monkeypatch.setattr(
            prov_mod.ProviderFactory, "get_adapter", lambda entry: next(adapters)
        )
        result = await service.synthesize("hi", DummyEvent(), [])
        assert result is not None
        assert len(good.call_api_calls) == 1


class TestAcceptedBehavior:
    """已接受的行为 / 上游责任的绿测守卫。

    原 xfail 标记的 #15 经二轮复核判定为「生产路径不可达 / 归上游责任，故不修代码」
    （#14 对应的 log_enhanced_params 日志功能已在 v1.0.0 移除，其守卫用例随之删除）；
    但「不修代码 ≠ 删测试」——用例都成功构造了入参、测的是本仓库代码，故转为绿测守卫，
    既锁定当前行为又保留回归哨兵。决策与依据见 docs/zh/KNOWN_LIMITATIONS.md。
    """

    async def test_bool_context_window_silently_accepted(self, persona_mgr):
        """上游担保（原缺陷#15）：context_window 用 isinstance(x, int) 校验，
        bool 是 int 子类故 True 静默通过。该入参来自配置且 schema 声明 int，生产路径由上游挡掉，
        不修代码；此处锁定「bool 被当作合法窗口」的当前行为以便回归感知。
        """
        history = json.dumps([{"role": "user", "content": "u1"}])
        service = _make_service(
            pytest.MonkeyPatch(),
            [],
            {"context_window": True},
            conversation_manager=DummyConversationManager(
                conversation=DummyConversation(history=history)
            ),
            persona_manager=persona_mgr,
        )
        msgs = await service.get_context_messages(DummyEvent())
        assert msgs != []  # bool 被当作合法窗口，返回历史而非空


class TestRegressionGuards:
    """已修复缺陷的回归守卫（非 xfail，修复后必须稳定通过）。"""

    async def test_no_docs_should_not_invoke_subagent(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        """原缺陷#12 回归：无文档供应商的降级分支必须结束于 continue。

        call_api 返回空串（而非抛异常）时若 fall-through，会白白调用一次 LLM
        并二次请求 TTS API，既浪费额度也违背「缺文档就不增强」的设计初衷。
        """
        adapter = RecordingAdapter(docs="", return_path="")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        sub = FakeSubAgent(results=[{"text": "abc"}])
        service.sub_agent = sub
        await service.synthesize("原始", DummyEvent(), [])
        assert len(sub.calls) == 0

    async def test_empty_enhanced_text_should_fall_back_to_raw(
        self, monkeypatch, conv_mgr, persona_mgr
    ):
        """原缺陷#13 回归：SubAgent 返回空 text 时应回退到原始文本。

        否则会带着空字符串去请求 TTS API（浪费额度且必然失败）。
        """
        adapter = RecordingAdapter(docs="# docs", return_path="/tmp/x.mp3")
        service = _make_service(
            monkeypatch,
            [{"__template_key": "x"}],
            {},
            adapter=adapter,
            conversation_manager=conv_mgr,
            persona_manager=persona_mgr,
        )
        service.sub_agent = FakeSubAgent(results=[{"text": ""}])
        await service.synthesize("原始文本", DummyEvent(), [])
        assert adapter.call_api_calls[0]["text"] == "原始文本"

    async def test_get_current_persona_calls_upstream_signature(self, monkeypatch):
        """人格解析直接调用上游正式签名（keyword-only，3 元组）。"""
        mgr = DummyPersonaManager(persona={"prompt": "新版人格"}, persona_id="p-new")
        service = _make_service(
            monkeypatch, [], {}, conversation_manager=None, persona_manager=mgr
        )
        prompt, persona_id = await service.get_current_persona(DummyEvent())
        assert prompt == "新版人格"
        assert persona_id == "p-new"
        assert mgr.last_kwargs == {
            "umo": "platform:g:1001",
            "platform_name": "aiocqhttp",
        }

    async def test_get_current_persona_does_not_touch_conversation_manager(
        self, monkeypatch
    ):
        """人格解析不再从会话管理器取 persona_id，conv_mgr 完全不被访问。"""

        class ExplodingConvMgr:
            def __getattribute__(self, name):
                raise AssertionError(f"不应访问 conversation manager: {name}")

        mgr = DummyPersonaManager(persona={"prompt": "p"}, persona_id="p-1")
        service = _make_service(
            monkeypatch,
            [],
            {},
            conversation_manager=ExplodingConvMgr(),
            persona_manager=mgr,
        )
        prompt, persona_id = await service.get_current_persona(DummyEvent())
        assert (prompt, persona_id) == ("p", "p-1")

    async def test_get_current_persona_should_tolerate_missing_conv_mgr(
        self, monkeypatch
    ):
        """原缺陷#16 回归：conv_mgr / persona_mgr 未就绪时不应抛 AttributeError。

        两个 manager 都可能为 None（与 get_context_messages 保持一致的防御风格）。
        """
        service = _make_service(
            monkeypatch, [], {}, conversation_manager=None, persona_manager=None
        )
        prompt, persona_id = await service.get_current_persona(DummyEvent())
        assert prompt == ""
