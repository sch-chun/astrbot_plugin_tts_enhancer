"""AstrBot 真实 API 的契约冒烟测试。

``conftest.py`` 里的替身（Dummy*）是照着 AstrBot 的接口形状手写的。上游一旦
改名、改签名或改返回结构，替身不会自己失败，整套测试就会「绿着但失真」——
这正是本套件此前 DummyProvider 过于宽松、DummyContext 形参名对不上的根因。

本文件用反射直接盯住替身所依赖的真实符号，把这些静默漂移变成红色。

注意：AstrBot 内部存在循环导入（``persona_mgr`` → ``astrbot.api`` →
``provider.manager`` → ``persona_mgr``），因此这里一律在测试函数内延迟导入，
与 ``test_sub_agent.py`` 导入 ``ToolSet`` 的做法保持一致。
"""

import inspect


def test_plugin_service_registry_contract():
    """LivingMemoryBridge 依赖 AstrBot 4.30.4+ 的插件间服务 API。"""
    from astrbot.api.star import ServiceUnavailableError
    from astrbot.core.star.plugin_service import PluginServiceRegistry

    assert issubclass(ServiceUnavailableError, Exception)
    require = PluginServiceRegistry.require
    assert inspect.iscoroutinefunction(require)
    params = inspect.signature(require).parameters
    for name in ("plugin_id", "service_id", "timeout"):
        assert name in params, f"PluginServiceRegistry.require 缺少参数 {name}"
    assert params["timeout"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["timeout"].default == 5


def test_provider_text_chat_is_async_and_takes_plugin_kwargs():
    """sub_agent.py 以关键字调用 text_chat，这些参数名必须依旧存在。"""
    from astrbot.core.provider.provider import Provider

    assert inspect.iscoroutinefunction(Provider.text_chat)
    params = inspect.signature(Provider.text_chat).parameters
    for name in ("prompt", "session_id", "system_prompt", "func_tool"):
        assert name in params, f"Provider.text_chat 缺少参数 {name}"


def test_provider_get_models_is_async():
    """DummyProvider.get_models 是 async，真实基类必须一致。"""
    from astrbot.core.provider.provider import Provider

    assert inspect.iscoroutinefunction(Provider.get_models)


def test_llm_response_exposes_fields_read_by_subagent():
    """sub_agent.py 读取 tools_call_name / tools_call_args / completion_text。"""
    from astrbot.core.provider.entities import LLMResponse

    resp = LLMResponse(role="assistant", completion_text="hi")
    assert resp.completion_text == "hi"
    assert resp.tools_call_name == []
    assert resp.tools_call_args == []


def test_resolve_selected_persona_matches_min_supported_astrbot():
    """钉住 AstrBot 4.30.4 起沿用的正式签名：仅 keyword-only 的 umo / platform_name。

    插件已声明 ``astrbot_version: ">=4.30.4"`` 并删除旧签名的兼容层，因此这里
    不再容忍 ``conversation_persona_id``：该参数一旦回魂，说明最低版本声明或
    调用点需要重新对齐。
    """
    from astrbot.core.persona_mgr import PersonaManager

    params = inspect.signature(PersonaManager.resolve_selected_persona).parameters
    assert "conversation_persona_id" not in params, (
        "上游重新引入 conversation_persona_id，请复核插件的最低 AstrBot 版本声明"
    )
    for name in ("umo", "platform_name"):
        assert name in params, f"resolve_selected_persona 缺少参数 {name}"
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, (
            f"resolve_selected_persona 的 {name} 不再是 keyword-only"
        )


def test_context_get_using_provider_param_is_umo():
    """插件以位置传参调用 get_using_provider，其真实形参名是 umo。

    位置传参让「形参名不一致」这件事完全无声：一旦上游改名，插件的调用仍能
    跑通，但任何未来的关键字调用会静默失效。这里先把名字钉住。
    """
    from astrbot.core.star.context import Context

    params = inspect.signature(Context.get_using_provider).parameters
    assert "umo" in params, (
        "Context.get_using_provider 的形参不再是 umo，"
        "请检查 sub_agent.py 中按位置传入 session_id 的三处调用"
    )


def test_context_get_provider_by_id_param():
    """sub_agent.py 按位置传参调用，形参名同样钉住。"""
    from astrbot.core.star.context import Context

    params = inspect.signature(Context.get_provider_by_id).parameters
    assert "provider_id" in params


def test_conversation_still_exposes_legacy_history_field():
    """get_context_messages 读 ``conv.history``（JSON 字符串）再按 user 条数截窗口。

    AstrBot 4.30 把会话存储换成事件溯源，``Conversation`` 现在是 legacy 读面；
    插件这段读取被 ``try/except`` 包着，字段一旦消失只会 warning + 返回空上下文，
    表现为「上下文窗口忽然失效」，很难归因。这里把字段钉住，等上游再动存储时
    先变红。
    """
    from dataclasses import fields

    from astrbot.core.db.po import Conversation

    names = {f.name for f in fields(Conversation)}
    for name in ("history", "persona_id"):
        assert name in names, (
            f"po.Conversation 不再有 {name} 字段，"
            "请复核 tts_service.get_context_messages 的会话读取路径"
        )


def test_conversation_manager_read_api_shape():
    """插件以两参位置调用取会话，用一参位置调用取当前会话 ID。"""
    from astrbot.core.conversation_mgr import ConversationManager

    get_conv = inspect.signature(ConversationManager.get_conversation).parameters
    for name in ("unified_msg_origin", "conversation_id"):
        assert name in get_conv, f"get_conversation 缺少参数 {name}"
    assert get_conv["create_if_not_exists"].default is False, (
        "get_conversation 的 create_if_not_exists 默认值不再是 False，"
        "插件按两参位置调用，需确认不会意外建出空会话"
    )

    get_curr = inspect.signature(
        ConversationManager.get_curr_conversation_id
    ).parameters
    assert "unified_msg_origin" in get_curr, (
        "get_curr_conversation_id 的形参不再是 unified_msg_origin"
    )
