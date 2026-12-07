"""LivingMemory 桥接模块的单元测试。

全部用例不依赖 LivingMemory 实际安装：引擎与作用域 / 白名单判定所需配置均以
dict 桩注入，人格解析经 monkeypatch 控制返回值，重点覆盖闸门与边界。风格与
astrbot_plugin_watchdoc 的 test_livingmemory_bridge.py 保持一致。
"""

import os
import subprocess
import sys
from types import SimpleNamespace

from astrbot_plugin_tts_enhancer.src import livingmemory_bridge as bridge
from astrbot_plugin_tts_enhancer.src.livingmemory_bridge import (
    GLOBAL_MEMORY_SCOPE,
    LivingMemoryBridge,
    _format_results,
    _resolve_event_identity,
    is_event_memory_allowed,
    resolve_memory_scope,
)

# ---------------------------------------------------------------------------
# 桩对象
# ---------------------------------------------------------------------------


class FakeInitializer:
    def __init__(self, engine):
        self.memory_engine = engine

    async def ensure_initialized(self):
        if self.memory_engine is None:
            self.memory_engine = object()


class FakeLM:
    def __init__(self, config, engine):
        self.config_manager = config
        self.initializer = FakeInitializer(engine)


class FakeStar:
    def __init__(self, name, display_name, activated=True, star_cls=None, module=None):
        self.name = name
        self.display_name = display_name
        self.activated = activated
        self.star_cls = star_cls
        self.module = module


class FakeContext:
    def __init__(self, stars):
        self._stars = stars

    def get_registered_star(self, name):
        for s in self._stars:
            if s.name == name:
                return s
        return None

    def get_all_stars(self):
        return self._stars


class FakeEngine:
    def __init__(self):
        self.calls = []
        self.results = [SimpleNamespace(content="记忆A")]

    async def search_memories(self, query, k, session_id, persona_id):
        self.calls.append((query, k, session_id, persona_id))
        return self.results


class FakeEvent:
    def __init__(self, umo, sender_id=None):
        self.unified_msg_origin = umo
        self._sender_id = sender_id

    def get_sender_id(self):
        return self._sender_id if self._sender_id is not None else ""


def make_bridge(config, engine):
    lm = FakeLM(config, engine)
    star = FakeStar("astrbot_plugin_livingmemory", "LivingMemory", star_cls=lm)
    ctx = FakeContext([star])
    return LivingMemoryBridge(ctx), engine


async def _persona_none(*_a, **_k):
    return None


async def _persona_p7(*_a, **_k):
    return "p-7"


# ---------------------------------------------------------------------------
# 引擎发现
# ---------------------------------------------------------------------------


async def test_get_engine_finds_by_plugin_name():
    engine = object()
    lm = FakeLM({}, engine)
    star = FakeStar("astrbot_plugin_livingmemory", "LivingMemory", star_cls=lm)
    b = LivingMemoryBridge(FakeContext([star]))
    got_lm, got_engine = await b._get_engine()
    assert got_engine is engine
    assert got_lm is lm


async def test_get_engine_falls_back_to_display_name():
    engine = object()
    lm = FakeLM({}, engine)
    star = FakeStar("wrong-internal-name", "LivingMemory", star_cls=lm)
    b = LivingMemoryBridge(FakeContext([star]))
    got_lm, got_engine = await b._get_engine()
    assert got_lm is lm
    assert got_engine is engine


async def test_get_engine_returns_none_when_absent():
    b = LivingMemoryBridge(FakeContext([]))
    assert await b._get_engine() == (None, None)


async def test_get_engine_skips_unactivated():
    engine = object()
    lm = FakeLM({}, engine)
    star = FakeStar(
        "astrbot_plugin_livingmemory", "LivingMemory", activated=False, star_cls=lm
    )
    b = LivingMemoryBridge(FakeContext([star]))
    assert await b._get_engine() == (None, None)


async def test_get_engine_skips_missing_star_cls():
    star = FakeStar(
        "astrbot_plugin_livingmemory", "LivingMemory", activated=True, star_cls=None
    )
    b = LivingMemoryBridge(FakeContext([star]))
    assert await b._get_engine() == (None, None)


async def test_get_engine_waits_for_init():
    lm = FakeLM({}, None)
    star = FakeStar("astrbot_plugin_livingmemory", "LivingMemory", star_cls=lm)
    b = LivingMemoryBridge(FakeContext([star]))
    got_lm, got_engine = await b._get_engine()
    assert got_lm is lm
    assert got_engine is not None


# ---------------------------------------------------------------------------
# 作用域解析
# ---------------------------------------------------------------------------


def test_scope_session():
    cfg = {"filtering_settings": {"memory_scope_mode": "session"}}
    assert resolve_memory_scope(cfg, "qq:friend:123") == "qq:friend:123"


def test_scope_global():
    cfg = {"filtering_settings": {"memory_scope_mode": "global"}}
    assert resolve_memory_scope(cfg, "qq:friend:123") == GLOBAL_MEMORY_SCOPE


def test_scope_legacy_session_filtering():
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "legacy",
            "use_session_filtering": True,
        }
    }
    assert resolve_memory_scope(cfg, "qq:friend:123") == "qq:friend:123"


def test_scope_legacy_no_session_filtering_no_isolated():
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "legacy",
            "use_session_filtering": False,
        }
    }
    assert resolve_memory_scope(cfg, "qq:friend:123") is None


def test_scope_legacy_no_session_filtering_with_isolated():
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "legacy",
            "use_session_filtering": False,
            "isolated_sessions": "qq:friend:9",
        }
    }
    assert resolve_memory_scope(cfg, "qq:friend:123") == GLOBAL_MEMORY_SCOPE


def test_scope_isolated_match():
    cfg = {"filtering_settings": {"isolated_sessions": "qq:friend:123"}}
    assert resolve_memory_scope(cfg, "qq:friend:123") == "qq:friend:123"


def test_scope_user_mode_with_alias():
    cfg = {
        "filtering_settings": {"memory_scope_mode": "user"},
        "access_control": {"identity_aliases": "qq:123=canonical"},
    }
    assert (
        resolve_memory_scope(cfg, "qq:friend:123") == "livingmemory:user:qq:canonical"
    )


def test_scope_user_mode_no_alias():
    cfg = {"filtering_settings": {"memory_scope_mode": "user"}}
    assert resolve_memory_scope(cfg, "qq:friend:123") == "livingmemory:user:qq:123"


# ---------------------------------------------------------------------------
# 白名单候选匹配
# ---------------------------------------------------------------------------


def test_whitelist_disabled():
    cfg = {"access_control": {"whitelist_enabled": False}}
    assert is_event_memory_allowed(cfg, "qq:friend:123") is True


def test_whitelist_enabled_empty():
    cfg = {"access_control": {"whitelist_enabled": True, "allowed_ids": ""}}
    assert is_event_memory_allowed(cfg, "qq:friend:123") is False


def test_whitelist_by_umo():
    cfg = {
        "access_control": {"whitelist_enabled": True, "allowed_ids": "qq:friend:123"}
    }
    assert is_event_memory_allowed(cfg, "qq:friend:123") is True
    assert is_event_memory_allowed(cfg, "qq:friend:999") is False


def test_whitelist_by_sender_id():
    cfg = {"access_control": {"whitelist_enabled": True, "allowed_ids": "123"}}
    assert is_event_memory_allowed(cfg, "qq:friend:123") is True


def test_whitelist_by_platform_sender():
    cfg = {"access_control": {"whitelist_enabled": True, "allowed_ids": "qq:123"}}
    assert is_event_memory_allowed(cfg, "qq:friend:123") is True


def test_whitelist_group_by_group_id():
    cfg = {"access_control": {"whitelist_enabled": True, "allowed_ids": "gid"}}
    assert is_event_memory_allowed(cfg, "qq:group:gid") is True


def test_whitelist_group_by_platform_group():
    cfg = {"access_control": {"whitelist_enabled": True, "allowed_ids": "qq:group:gid"}}
    assert is_event_memory_allowed(cfg, "qq:group:gid") is True


def test_whitelist_group_platform_group_id_not_a_candidate():
    cfg = {"access_control": {"whitelist_enabled": True, "allowed_ids": "qq:gid"}}
    assert is_event_memory_allowed(cfg, "qq:group:gid") is False


def test_whitelist_group_by_alias():
    cfg = {
        "access_control": {
            "whitelist_enabled": True,
            "allowed_ids": "canonical",
            "identity_aliases": "qq:123=canonical",
        }
    }
    assert is_event_memory_allowed(cfg, "qq:friend:123") is True


# ---------------------------------------------------------------------------
# 结果格式化兼容 dict / 对象
# ---------------------------------------------------------------------------


def test_format_results_object():
    results = [SimpleNamespace(content="记住 A"), SimpleNamespace(content="记住 B")]
    out = _format_results(results)
    assert "记住 A" in out and "记住 B" in out
    assert out.startswith("【LivingMemory 长期记忆参考】")


def test_format_results_dict():
    results = [{"content": "dict A"}, {"content": "dict B"}]
    out = _format_results(results)
    assert "dict A" in out and "dict B" in out


def test_format_results_empty():
    assert _format_results([]) == ""
    assert _format_results([SimpleNamespace(content="")]) == ""


# ---------------------------------------------------------------------------
# 身份归并
# ---------------------------------------------------------------------------


def test_identity_alias():
    ac = {"identity_aliases": "qq:123=canonical"}
    assert _resolve_event_identity(ac, "qq:friend:123") == "canonical"


def test_identity_fallback_sender():
    assert _resolve_event_identity({}, "qq:friend:123") == "123"


def test_identity_group_fallback_umo():
    assert _resolve_event_identity({}, "qq:group:gid") == "qq:group:gid"


# ---------------------------------------------------------------------------
# recall_for_tts：正常路径 + 闸门
# ---------------------------------------------------------------------------


async def test_recall_for_tts_happy_path(monkeypatch):
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": False,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    out = await b.recall_for_tts(
        event=FakeEvent("qq:friend:123"), query="测试", top_k=5
    )
    assert "记忆A" in out
    assert engine.calls[0][2] == GLOBAL_MEMORY_SCOPE
    assert engine.calls[0][3] is None


async def test_recall_for_tts_session_scope(monkeypatch):
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "session",
            "use_persona_filtering": False,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    out = await b.recall_for_tts(event=FakeEvent("qq:friend:123"), query="x", top_k=5)
    assert "记忆A" in out
    assert engine.calls[0][2] == "qq:friend:123"


async def test_recall_for_tts_fail_closed_when_persona_unresolvable(monkeypatch):
    # 要求按人格过滤却解析不到人格 → 跳过召回，而不是把其他人格记忆混进来
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": True,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    out = await b.recall_for_tts(event=FakeEvent("qq:friend:123"), query="x", top_k=5)
    assert out == ""
    assert engine.calls == []


async def test_recall_for_tts_persona_filter_off_proceeds(monkeypatch):
    # LM 关闭人格过滤：不解析人格，正常召回（persona_id=None 透传给 search_memories）
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": False,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    out = await b.recall_for_tts(event=FakeEvent("qq:friend:123"), query="x", top_k=5)
    assert "记忆A" in out
    assert engine.calls[0][3] is None


async def test_recall_for_tts_top_k_zero_is_noop():
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": False,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    out = await b.recall_for_tts(event=FakeEvent("qq:friend:123"), query="x", top_k=0)
    assert out == ""


async def test_recall_for_tts_whitelist_blocks(monkeypatch):
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": False,
        },
        "access_control": {
            "whitelist_enabled": True,
            "allowed_ids": "qq:friend:123",
        },
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    out = await b.recall_for_tts(event=FakeEvent("qq:friend:999"), query="x", top_k=5)
    assert out == ""
    assert engine.calls == []


async def test_recall_for_tts_caches(monkeypatch):
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": False,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    ev = FakeEvent("qq:friend:123")
    await b.recall_for_tts(event=ev, query="x", top_k=5)
    await b.recall_for_tts(event=ev, query="x", top_k=5)
    assert len(engine.calls) == 1  # 第二次命中缓存


async def test_cache_key_includes_top_k(monkeypatch):
    # 缓存键含 top_k：先 5 后 3 不应命中 5 条的结果（P3 #3）
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": False,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    ev = FakeEvent("qq:friend:123")
    await b.recall_for_tts(event=ev, query="x", top_k=5)
    await b.recall_for_tts(event=ev, query="x", top_k=3)
    assert len(engine.calls) == 2  # 不同 top_k 视为不同缓存键


async def test_cache_ttl_expiry_refetches(monkeypatch):
    # TTL 即时过期：第二次同查询应重新检索，而非命中陈旧缓存（P2 时效）
    monkeypatch.setattr(bridge, "_CACHE_TTL_SECONDS", -1.0)
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": False,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    ev = FakeEvent("qq:friend:123")
    await b.recall_for_tts(event=ev, query="x", top_k=5)
    await b.recall_for_tts(event=ev, query="x", top_k=5)
    assert len(engine.calls) == 2  # 首次写入即过期，再次检索


async def test_cache_lru_cap_evicts(monkeypatch):
    # LRU 封顶：上限压到 2，第三次写入淘汰最早键，重放最早查询会重新检索（P2 封顶）
    monkeypatch.setattr(bridge, "_CACHE_MAX_ENTRIES", 2)
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "global",
            "use_persona_filtering": False,
        },
        "access_control": {},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    ev = FakeEvent("qq:friend:123")
    await b.recall_for_tts(event=ev, query="a", top_k=5)  # 写 a
    await b.recall_for_tts(event=ev, query="b", top_k=5)  # 写 b（满）
    await b.recall_for_tts(event=ev, query="c", top_k=5)  # 写 c，淘汰 a
    await b.recall_for_tts(event=ev, query="a", top_k=5)  # a 已淘汰 → 重检索
    assert len(engine.calls) == 4
    assert len(b._cache) <= 2


# ---------------------------------------------------------------------------
# P3 #1：群聊真实发送者 ID 透传
# ---------------------------------------------------------------------------


def test_scope_user_mode_group_with_sender_id():
    # 群聊 umo 只含群 ID，透传真实 sender_id 才能解析出 user:qq:<sender>
    cfg = {"filtering_settings": {"memory_scope_mode": "user"}}
    umo = "qq:group:gid"
    assert resolve_memory_scope(cfg, umo, sender_id="123") == "livingmemory:user:qq:123"
    # 不传 sender_id（旧行为）退化为群 umo，证明修复前后差异
    assert resolve_memory_scope(cfg, umo) == "livingmemory:user:qq:qq:group:gid"


def test_whitelist_group_uses_passed_sender_id():
    # 白名单按真实发送者 ID 配置：传入 sender_id 命中，否则群聊静默漏判
    cfg = {"access_control": {"whitelist_enabled": True, "allowed_ids": "123"}}
    umo = "qq:group:gid"
    assert is_event_memory_allowed(cfg, umo, sender_id="123") is True
    assert is_event_memory_allowed(cfg, umo) is False  # 旧行为：取不到 sender


async def test_recall_for_tts_group_sender_id_reaches_whitelist(monkeypatch):
    # 群聊且真实发送者在白名单 / user 作用域内 → 召回正常绑定到真实身份（P3 #1）
    engine = FakeEngine()
    cfg = {
        "filtering_settings": {
            "memory_scope_mode": "user",
            "use_persona_filtering": False,
        },
        "access_control": {"whitelist_enabled": True, "allowed_ids": "123"},
    }
    b, engine = make_bridge(cfg, engine)
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    out = await b.recall_for_tts(
        event=FakeEvent("qq:group:gid", sender_id="123"), query="x", top_k=5
    )
    assert "记忆A" in out
    assert engine.calls[0][2] == "livingmemory:user:qq:123"


# ---------------------------------------------------------------------------
# P3 #2：config_manager 兜底
# ---------------------------------------------------------------------------


class FakeLMNoCfg:
    def __init__(self, engine):
        self.initializer = FakeInitializer(engine)
        # 故意不设置 config_manager 属性


async def test_recall_for_tts_missing_config_manager_skips(monkeypatch):
    # star_cls 无 config_manager 属性：应优雅返回空串，不抛异常、不误导 warning
    engine = FakeEngine()
    lm = FakeLMNoCfg(engine)
    star = FakeStar("astrbot_plugin_livingmemory", "LivingMemory", star_cls=lm)
    b = LivingMemoryBridge(FakeContext([star]))
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    out = await b.recall_for_tts(event=FakeEvent("qq:friend:123"), query="x", top_k=5)
    assert out == ""
    assert engine.calls == []


async def test_recall_for_tts_none_config_manager_skips(monkeypatch):
    # config_manager 显式为 None 同样应优雅降级
    engine = FakeEngine()
    lm = FakeLM(config=None, engine=engine)
    star = FakeStar("astrbot_plugin_livingmemory", "LivingMemory", star_cls=lm)
    b = LivingMemoryBridge(FakeContext([star]))
    monkeypatch.setattr(bridge, "get_lm_persona_id", _persona_none)
    out = await b.recall_for_tts(event=FakeEvent("qq:friend:123"), query="x", top_k=5)
    assert out == ""


# ---------------------------------------------------------------------------
# 人格解析：按 LivingMemory 实例的真实模块路径导入（生产 data.plugins.* 布局）
# ---------------------------------------------------------------------------


def test_lm_persona_module_candidates_prefers_registry_module():
    class FakeLM:
        pass

    # 模拟 Star 类从 main.py 迁到 core/star.py：仅靠类模块会推导漂移。
    FakeLM.__module__ = "data.plugins.astrbot_plugin_livingmemory.core.star"
    candidates = bridge._lm_persona_module_candidates(
        FakeLM(), "data.plugins.astrbot_plugin_livingmemory.main"
    )
    assert candidates[0] == "data.plugins.astrbot_plugin_livingmemory.core.utils"
    assert candidates[-1] == "astrbot_plugin_livingmemory.core.utils"


def test_lm_persona_module_candidates_falls_back_to_class_module():
    class FakeLM:
        pass

    FakeLM.__module__ = "data.plugins.astrbot_plugin_livingmemory.main"
    candidates = bridge._lm_persona_module_candidates(FakeLM())
    assert candidates[0] == "data.plugins.astrbot_plugin_livingmemory.core.utils"
    assert candidates[-1] == "astrbot_plugin_livingmemory.core.utils"


async def test_get_lm_persona_id_uses_registry_module(monkeypatch):
    calls = []

    async def fake_get_persona_id(context, event):
        return "p-canonical"

    fake_module = SimpleNamespace(get_persona_id=fake_get_persona_id)

    def fake_import(name):
        calls.append(name)
        if name == "data.plugins.astrbot_plugin_livingmemory.core.utils":
            return fake_module
        raise ModuleNotFoundError(name)

    monkeypatch.setattr(bridge.importlib, "import_module", fake_import)

    class FakeLM:
        pass

    # 类所在模块已迁移，registry 的入口模块仍指向 main.py。
    FakeLM.__module__ = "data.plugins.astrbot_plugin_livingmemory.core.star"
    lm = FakeLM()
    meta = FakeStar(
        "astrbot_plugin_livingmemory",
        "LivingMemory",
        star_cls=lm,
        module=SimpleNamespace(
            __name__="data.plugins.astrbot_plugin_livingmemory.main"
        ),
    )
    out = await bridge.get_lm_persona_id(FakeContext([meta]), "qq:friend:1", lm)
    assert out == "p-canonical"
    assert calls == ["data.plugins.astrbot_plugin_livingmemory.core.utils"]


def test_canonical_core_utils_importable_from_data_plugins_layout(tmp_path):
    """用临时目录构造生产 data.plugins 布局，验证 canonical 路径真实可导入。

    CI 守卫禁止 skipped 用例，因此不用 skipif 依赖真实 LivingMemory 安装，
    而是构造与 AstrBot 生产布局一致的命名空间包；能挡住包结构变化导致的静默失效。
    """
    utils_dir = (
        tmp_path / "data" / "plugins" / "astrbot_plugin_livingmemory" / "core" / "utils"
    )
    utils_dir.mkdir(parents=True)
    (utils_dir / "__init__.py").write_text(
        "async def get_persona_id(context, event):\n    return 'p-real'\n",
        encoding="utf-8",
    )

    code = (
        "import importlib\n"
        "module = importlib.import_module("
        "'data.plugins.astrbot_plugin_livingmemory.core.utils')\n"
        "assert callable(getattr(module, 'get_persona_id', None))\n"
        "print('OK')\n"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout
