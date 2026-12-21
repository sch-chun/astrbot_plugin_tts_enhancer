"""LivingMemory 插件服务桥接模块的单元测试。

全部用例不依赖 LivingMemory 实际安装：通过 Context.service 的桩注入
memory-recall 服务句柄，重点覆盖服务发现、凭证校验、参数截断与完整降级。
"""

import pytest
from astrbot_plugin_tts_enhancer.src import livingmemory_bridge as bridge
from astrbot_plugin_tts_enhancer.src.livingmemory_bridge import (
    LM_PLUGIN_ID,
    LM_RECALL_SERVICE_ID,
    MAX_SERVICE_LIMIT,
    LivingMemoryBridge,
    ServiceUnavailableError,
    _format_results,
)

# ---------------------------------------------------------------------------
# 桩对象
# ---------------------------------------------------------------------------


class FakeMemoryService:
    """memory-recall 服务句柄替身，记录调用参数并返回预设结果。"""

    def __init__(self, hits=None, exc: Exception | None = None):
        self.hits = (
            hits
            if hits is not None
            else [
                {
                    "id": 1,
                    "text": "用户喜欢温柔偏慢的语速",
                    "score": 0.9,
                    "metadata": {},
                }
            ]
        )
        self.exc = exc
        self.calls: list[dict] = []

    async def search(self, query, *, grant, limit=5, **kwargs):
        self.calls.append(
            {
                "query": query,
                "grant": grant,
                "limit": limit,
                "extra_kwargs": kwargs,
            }
        )
        if self.exc is not None:
            raise self.exc
        return self.hits


class FakeRegistry:
    """PluginServiceRegistry 替身，记录 require 调用。"""

    def __init__(self, handle=None, require_exc: Exception | None = None):
        self.handle = handle
        self.require_exc = require_exc
        self.require_calls: list[tuple[str, str, float]] = []

    async def require(self, plugin_id, service_id, *, timeout=5):
        self.require_calls.append((plugin_id, service_id, timeout))
        if self.require_exc is not None:
            raise self.require_exc
        return self.handle


class FakeContext:
    def __init__(self, service=None):
        if service is not None:
            self.service = service


def make_bridge(handle=None, require_exc=None):
    service = FakeMemoryService() if handle is None and require_exc is None else handle
    registry = FakeRegistry(service, require_exc=require_exc)
    return LivingMemoryBridge(FakeContext(registry)), registry, service


# ---------------------------------------------------------------------------
# 结果格式化
# ---------------------------------------------------------------------------


def test_format_results_text_field():
    out = _format_results([{"id": 1, "text": "记住 A"}, {"id": 2, "text": "记住 B"}])
    assert out == "【LivingMemory 长期记忆参考】\n- 记住 A\n- 记住 B"


def test_format_results_content_fallback():
    out = _format_results([{"content": "旧式 A"}])
    assert "旧式 A" in out
    assert out.startswith("【LivingMemory 长期记忆参考】")


def test_format_results_empty():
    assert _format_results([]) == ""
    assert _format_results([{"text": "   "}]) == ""
    assert _format_results([{"id": 1}]) == ""


# ---------------------------------------------------------------------------
# 正常路径
# ---------------------------------------------------------------------------


async def test_recall_uses_memory_recall_service():
    b, registry, memory = make_bridge()
    out = await b.recall_for_tts(query="语音偏好", top_k=5, grant="lm_grant")
    assert "用户喜欢温柔偏慢的语速" in out
    assert out.startswith("【LivingMemory 长期记忆参考】")
    assert registry.require_calls == [(LM_PLUGIN_ID, LM_RECALL_SERVICE_ID, 0)]
    assert len(memory.calls) == 1
    call = memory.calls[0]
    assert call["query"] == "语音偏好"
    assert call["grant"] == "lm_grant"
    assert call["limit"] == 5
    # 当前消息授权省略 origin，由 LivingMemory 通过当前消息事件解析会话/人格
    assert "origin" not in call["extra_kwargs"]


async def test_query_is_trimmed_and_grant_is_trimmed():
    b, _registry, memory = make_bridge()
    await b.recall_for_tts(query="  偏好  ", top_k=3, grant="  lm_grant  ")
    assert memory.calls[0]["query"] == "偏好"
    assert memory.calls[0]["grant"] == "lm_grant"


async def test_top_k_is_clamped_to_service_limit():
    b, _registry, memory = make_bridge()
    await b.recall_for_tts(query="x", top_k=50, grant="lm_grant")
    assert memory.calls[0]["limit"] == MAX_SERVICE_LIMIT == 20


async def test_empty_hits_returns_empty_string():
    memory = FakeMemoryService(hits=[])
    b, _registry, _memory = make_bridge(memory)
    assert await b.recall_for_tts(query="x", top_k=5, grant="lm_grant") == ""


# ---------------------------------------------------------------------------
# 闸门：不满足条件时不触碰服务
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("top_k", [0, -1])
async def test_non_positive_top_k_is_noop(top_k):
    b, registry, _memory = make_bridge()
    assert await b.recall_for_tts(query="x", top_k=top_k, grant="lm_grant") == ""
    assert registry.require_calls == []


@pytest.mark.parametrize("query", ["", "   ", None])
async def test_empty_query_is_noop(query):
    b, registry, _memory = make_bridge()
    assert await b.recall_for_tts(query=query, top_k=5, grant="lm_grant") == ""
    assert registry.require_calls == []


async def test_missing_grant_skips_without_requiring_service():
    b, registry, _memory = make_bridge()
    assert await b.recall_for_tts(query="x", top_k=5, grant="") == ""
    assert await b.recall_for_tts(query="x", top_k=5, grant="   ") == ""
    assert registry.require_calls == []


async def test_context_without_service_registry_skips():
    b = LivingMemoryBridge(FakeContext())
    assert await b.recall_for_tts(query="x", top_k=5, grant="lm_grant") == ""


# ---------------------------------------------------------------------------
# 降级：服务不可用 / 授权错误 / 参数错误 / 其他异常
# ---------------------------------------------------------------------------


async def test_service_unavailable_on_require_returns_empty():
    b, registry, _memory = make_bridge(require_exc=ServiceUnavailableError("down"))
    assert await b.recall_for_tts(query="x", top_k=5, grant="lm_grant") == ""
    assert len(registry.require_calls) == 1


async def test_unexpected_require_error_returns_empty():
    b, _registry, _memory = make_bridge(require_exc=RuntimeError("boom"))
    assert await b.recall_for_tts(query="x", top_k=5, grant="lm_grant") == ""


@pytest.mark.parametrize(
    "exc",
    [
        ServiceUnavailableError("unloaded"),
        PermissionError("Invalid or revoked plugin grant"),
        ValueError("limit must be an integer from 1 to 20"),
        RuntimeError("search failed"),
    ],
)
async def test_search_errors_degrade_to_empty(exc):
    memory = FakeMemoryService(exc=exc)
    b, _registry, _memory = make_bridge(memory)
    assert await b.recall_for_tts(query="x", top_k=5, grant="lm_grant") == ""
    assert len(memory.calls) == 1


async def test_diagnostics_import_fallback_exists():
    """模块暴露的异常类在缺少插件服务时也有回退定义。"""
    assert issubclass(bridge.ServiceUnavailableError, Exception)
