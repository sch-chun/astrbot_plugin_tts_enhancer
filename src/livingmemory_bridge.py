"""TTS Enhancer ↔ LivingMemory 桥接：通过插件服务 ``memory-recall`` 召回长期记忆。

仅依赖 AstrBot 的插件间服务契约（AstrBot >= 4.30.4、LivingMemory >= 2.17.0），
不再直接访问 LivingMemory 内部实例、配置或作用域实现；作用域、白名单、人格与
来源限制统一由 LivingMemory 服务端按授权凭证校验。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from astrbot.api import logger

try:
    from astrbot.api.star import ServiceUnavailableError
except ImportError:  # AstrBot < 4.30.4 尚无插件服务

    class ServiceUnavailableError(RuntimeError):  # type: ignore[no-redef]
        """Fallback when plugin services are unavailable."""


if TYPE_CHECKING:
    from astrbot.core.star.context import Context

LM_PLUGIN_ID = "lxfight/astrbot_plugin_livingmemory"
LM_RECALL_SERVICE_ID = "memory-recall"
MAX_SERVICE_LIMIT = 20


def _format_results(results: list[Any]) -> str:
    """把 memory-recall 返回的 MemoryHit 列表格式化为可注入 SubAgent 的文本块。

    兼容服务返回的 ``text`` 字段与旧式 ``content`` 字段；无有效内容返回空串。
    """
    lines: list[str] = []
    for r in results:
        if isinstance(r, dict):
            content = r.get("text") or r.get("content") or ""
        else:
            content = getattr(r, "text", None) or getattr(r, "content", "") or ""
        content = str(content).strip()
        if content:
            lines.append(f"- {content}")
    if not lines:
        return ""
    return "【LivingMemory 长期记忆参考】\n" + "\n".join(lines)


class LivingMemoryBridge:
    """封装 TTS Enhancer 调用 LivingMemory ``memory-recall`` 服务的全部逻辑。

    只暴露 ``recall_for_tts`` 一个方法；调用方传入 LivingMemory 管理页签发的
    「插件 · 当前消息只读」授权凭证，服务端通过当前消息事件解析会话、人格与
    白名单。未安装 / 未启用 / 授权缺失或失效 / 调用异常时一律降级返回空串，
    不阻塞 TTS 合成。
    """

    def __init__(self, context: Context) -> None:
        self._context = context
        self._warned: set[str] = set()

    def _warn_once(self, key: str, message: str, *, warning: bool = True) -> None:
        """同类提示只输出一次，避免每条语音都刷日志。"""
        if key in self._warned:
            return
        self._warned.add(key)
        if warning:
            logger.warning(message)
        else:
            logger.debug(message)

    async def recall_for_tts(
        self, *, query: str, top_k: int = 5, grant: str = ""
    ) -> str:
        """召回与本次 TTS 相关的长期记忆，返回可注入 SubAgent prompt 的文本。

        Args:
            query: 检索关键词（由调用方按 memory_retrieval 配置构造）。
            top_k: 召回条数；<=0 视为关闭，超过服务端上限 20 时按 20 处理。
            grant: LivingMemory 管理页签发的「插件 · 当前消息只读」授权凭证。

        Returns:
            记忆文本块（【LivingMemory 长期记忆参考】 开头）；不满足条件或
            任何环节失败时返回空串，绝不抛出异常。
        """
        if top_k <= 0:
            return ""
        query_text = str(query or "").strip()
        if not query_text:
            return ""
        grant = str(grant or "").strip()
        if not grant:
            self._warn_once(
                "grant",
                "[tts_enhancer] 已开启长期记忆检索但未配置 "
                "memory_retrieval_grant，跳过记忆召回",
            )
            return ""

        registry = getattr(self._context, "service", None)
        if registry is None:
            self._warn_once(
                "service_registry",
                "[tts_enhancer] 当前 AstrBot 不支持插件间服务（需 >=4.30.4），"
                "跳过记忆召回",
                warning=False,
            )
            return ""
        try:
            memory = await registry.require(
                LM_PLUGIN_ID, LM_RECALL_SERVICE_ID, timeout=0
            )
        except ServiceUnavailableError:
            self._warn_once(
                "unavailable",
                "[tts_enhancer] LivingMemory memory-recall 服务不可用"
                "（需 LivingMemory >=2.17.0 且已启用），跳过记忆召回",
                warning=False,
            )
            return ""
        except Exception as exc:  # noqa: BLE001
            self._warn_once(
                "require_error", f"[tts_enhancer] 获取 LivingMemory 服务失败: {exc}"
            )
            return ""

        limit = min(int(top_k), MAX_SERVICE_LIMIT)
        try:
            # 不传 origin：TTS 召回发生在当前消息事件执行期内，由 LivingMemory
            # 服务端按授权范围解析当前会话 / 发言者 / 人格与白名单。
            hits = await memory.search(query_text, grant=grant, limit=limit)
        except ServiceUnavailableError:
            self._warn_once(
                "unavailable_during_read",
                "[tts_enhancer] LivingMemory 服务在读取期间不可用，跳过记忆召回",
                warning=False,
            )
            return ""
        except PermissionError as exc:
            self._warn_once(
                "permission",
                f"[tts_enhancer] LivingMemory 授权无效或当前会话不在授权范围内: {exc}",
            )
            return ""
        except ValueError as exc:
            self._warn_once(
                "invalid", f"[tts_enhancer] LivingMemory 检索参数无效: {exc}"
            )
            return ""
        except Exception as exc:  # noqa: BLE001
            self._warn_once(
                "read_error", f"[tts_enhancer] 召回 LivingMemory 失败: {exc}"
            )
            return ""

        if not hits:
            return ""
        return _format_results(list(hits) if not isinstance(hits, list) else hits)
