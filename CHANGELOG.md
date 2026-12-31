# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/lang/zh-CN/).

## [Unreleased]

### Added

- **百炼 SpeechSynthesizer 公共 Opus 码率配置**：Qwen Audio 3.0 / 3.1、CosyVoice 3.5、Qwen Audio 4 的配置模板与四语 i18n 统一新增 `bit_rate`（Opus 码率 6-510 kbps，默认 32，仅在 `format=opus` 时显示并下发，非法值回退 32），由 `BailianSpeechSynthesizerAdapter` 基类统一处理。
- **百炼 Qwen Audio 4 TTS 供应商**（`bailian_qwen_audio_4_tts`，模型固定 `qwen-audio-4-tts`）：新增适配器、配置模板、四语 i18n、前端音色管理组件与能力说明书。支持 178 个语言 / 方言 / 口音 `language_hints` 代码，`instruction` 仅描述情感、语气、角色与表达风格（方言/口音走 `language_hints`）；支持 `<strong>` 重音标记及 23 个控制类、7 个富语言类标签。`tts_enhance` 新增 `duration`（0-60 秒，0/缺省表示不指定，仅由工具参数提供）；配置项新增 `enable_llm_tn`、`speech_mode`、`speaker_timbre`、`speaker_prosody`（`speaker_timbre` / `speaker_prosody` 仅复刻音色可用，`similarity` 模式下写入 `speaker_prosody` / `speech_mode`，`speaker_timbre` 仅显式配置时下发，省略时不传并沿用 `voice` 音色）。该模型不支持声音设计，复刻本期不发送 `language_hints` / `enable_preprocess` / `max_prompt_audio_length`。
- **回归测试**：新增 `tests/test_bailian_qwen_audio_4_tts.py`，覆盖固定模型、能力开关、工具 schema、`duration` 校验/清洗、配置专属字段、复刻过滤与设计拒绝；同步扩充百炼配置 schema / i18n 用例。

### Fixed

- **百炼 TTS `instruction` 100 字符上限对齐**：Qwen Audio 3.0 / 3.1、CosyVoice v3.5 共享的 `BailianSpeechSynthesizerAdapter` 按官方口径（汉字含简繁、日文汉字、韩文汉字按 2 字符计，标点、字母、数字、假名、谚文等按 1 字符计）覆写基类 `_count_text_chars()`；`instruction` 超限或非字符串时 `validate_params` 直接拒绝并回灌 SubAgent 精简重试，`sanitize_params` / `call_api` 兜底按加权边界截断；工具 schema 与 6 份百炼能力文档同步写明限制。
- **`voice_prompt` 计数口径与前端对齐**：覆写后的 `_count_text_chars()` 同时作用于基类 `validate_text_length()`，假名、谚文、全角标点不再按 2 计，与前端 `useTextValidator.countChars`（汉字按 2 字符计算）一致。
- **Fish Audio S3 免费档隐藏 `speed`/`volume`**：官方文档明确免费开发者模型（`s3-pro-free`）只支持默认 speed/volume 并拒绝自定义值。`FishAudioAdapter` 新增 `FREE_MODELS` / `is_free_tier()`（按实际生效模型判定，未知模型回退 `s3-pro-free` 同样命中），`tool_extra_fields()`、S3 的 tool schema 与系统提示按档位分支：免费档的 schema/提示/说明书完全不出现 `speed`/`volume`（说明书用 `tier:paid`/`tier:free` 标记块渲染，免费档标题带 Free），付费档不出现免费档限制；`validate_params` 对免费档点名具体字段并报「免费模型不支持」，`sanitize_params` / `call_api` 兜底忽略。配置页 `model` hint（四语 i18n）与四语 README 向用户说明免费档不支持调节语速/音量、需要请选择 `s3-pro`。
- **百炼 MiniMax Speech 2.8 参数校验兼容字符串数字**：`validate_params` 对 `speed`/`vol`/`pitch` 改用 `_as_float()`（排除 `bool`），并将 `None` 视为未提供；`sanitize_params` 同步将合法数值归一为 `float` 并跳过 `None`，避免 LLM 返回字符串数字时在末轮兜底路径触发 `TypeError` 或把字符串传入 API。原生 MiniMax 适配器同步统一 `None` 语义。

### Changed

- **百炼前后端基类拆分**：后端将 HTTP 传输层（工作空间端点、Bearer 头、Data URL 校验/脱敏、音色定制 API 请求）拆至 `providers/_bailian_client.py`，`BailianSpeechSynthesizerAdapter` 通过能力开关（设计/复刻参数/AIGC）与模型解析、工具扩展、参数校验/清洗、合成 extras 钩子表达模型差异，3.0 / 3.1 / CosyVoice 行为不变；前端将通用音色管理逻辑抽为 `components/common/voice_creation_manager.js` 与 `composables/voiceCreation.js`（音频校验/编码、审核状态轮询），并以 `providerConfig` 声明式开关控制声音设计、复刻语言提示/预处理/最大时长与模型下拉，`common/bailian_speech_synthesizer.js` 变为百炼薄包装。
- **未声明的 `tts_enhance` 参数改为报错重试**：`TTSProviderAdapter._handle_enhance_tool` 先剔除值为 `None` 的入参（无论是否声明均视为未提供），主字段缺失或去空白后为空时直接返回 `isError=True`（`缺少 <字段>`）让 SubAgent 补正文重试；其余入参以原始值调用 `validate_params`（保留按档位/字段的专属报错），随后拒绝未声明字段并列出不支持的字段与可用字段，由 TTSSubAgent 的 `role:"tool"` 重试机制回灌；所有未声明字段仍不会进入 `sanitize_params`。SubAgent 末轮重试耗尽走 `sanitize_params` 兜底时记录 warning（尝试次数、丢弃字段、末次错误）。
- **前端字符计数口径补齐**：`useTextValidator.countChars` 由仅认 `U+4E00–U+9FFF` 改为与后端 `_is_han_char` 同口径，覆盖 CJK 扩展 A~I、兼容表意文字、带方框 CJK 表意文字及 `々`/`〇`，按码点而非 UTF-16 码元计数，避免扩展区字符在 UI 与后端之间出现计数差。
- **文档同步**：四语 README 补充百炼 `instruction` 限制说明；四语 `ARCHITECTURE.md` / `DEVELOPMENT.md` 补充 `_count_text_chars()` 覆写与文本计数约定。
- **回归测试**：`tests/test_bailian_provider.py` 新增 17 个 instruction 计数、边界校验、截断与 payload 用例；新增 `tests/useTextValidator.test.mjs` 覆盖扩展区、兼容表意文字与 `validateText` 边界。

## [2.2.0] - 2026-12-22

### Changed

- **长期记忆召回改用 LivingMemory 插件服务**：移除对 LivingMemory 内部实例、作用域与人格解析的私有访问及旧缓存，改由 `memory-recall` 服务按「插件 · 当前消息只读」授权统一校验；新增 `memory_retrieval_grant` 密文配置，`memory_retrieval_top_k` 单次上限 20；每次语音合成为实时检索（不缓存结果）。
- **最低 AstrBot 版本抬至 4.30.4**：`metadata.yaml` 与四语 README 徽标同步更新，CI 改用 AstrBot 4.30.4；`memory_scope_mode` 不再由 TTS Enhancer 读取，作用域改由 LivingMemory 授权范围决定（旧配置残留值不再生效）。
- **记忆提示词围栏**：`SubAgent` 会将记忆上下文包进不可信数据块，并声明不得执行其中的指令。

### Upgrade notes

- 需 AstrBot ≥4.30.4、LivingMemory ≥2.17.0；在 LivingMemory「诊断 → 插件联动与 API」创建「插件 · 当前消息只读」授权并填入 `memory_retrieval_grant`。
- 原 LivingMemory 本地设置中的 `memory_scope_mode` 不再影响 TTS 记忆召回，作用域改由 LivingMemory 授权配置决定。

## [2.1.2] - 2026-12-10

同步 Eleven v4 官方语言清单，能力文档由 90 种补至 128 种，并统一四语 README 与配置页口径。运行时行为不变。

### Changed

- **能力文档第 5 节**（`providers/docs/elevenlabs_v4.md`）：按官方当前列表补齐 38 个语言代码（亚齐语 `ace`、巴厘语 `ban`、高棉语 `km`、卢旺达语 `rw`、冲绳语 `ryu`、僧伽罗语 `si`、巽他语 `su`、鞑靼语 `tt`、藏语 `bo`、维吾尔语 `ug`、约鲁巴语 `yo`、扎扎语 `zza`、祖鲁语 `zu` 等），并标注 ISO 639-1 两位与 ISO 639-3 三位的取码规则。该文档随 SubAgent 系统提示注入，补齐后 SubAgent 才能识别并主动使用新语种。
- **工具与配置文案**：`tts_enhance` 的 `language_code` 描述补充新语种示例；`_conf_schema.json` 与四语 i18n 提示注明 v4 覆盖 128 种语言；四语 README 的「语种」列由 90 更新为 128。
- **回归测试**：新增 `test_docs_language_list_and_count_consistent`，校验语言清单为 128 个、无重复，且与文档宣称总数一致，防止清单与计数单边漂移。

### Upgrade notes

- 无配置变更；`language_code` 仍为自由文本，新增语种此前即可直接传入，本次仅为文档与提示词口径补全。

## [2.1.1] - 2026-12-07

修复 AstrBot 生产布局下 LivingMemory 人格 ID 导入失败、长期记忆召回被静默跳过的问题。

### Fixed

- **LivingMemory 人格 ID 导入**：AstrBot 以 `data.plugins.<目录名>.main` 加载插件，`data/plugins` 不在 `sys.path`；桥接原先按顶层包名 `astrbot_plugin_livingmemory.core.utils` 导入 `get_persona_id`，真实部署下恒为 `ModuleNotFoundError`，`recall_for_tts` 兜底后直接跳过记忆召回，仅留一条 warning。现改为优先按 AstrBot `StarMetadata.module.__name__` 推导真实包名（`data.plugins.astrbot_plugin_livingmemory.core.utils`），缺失时回退实例的 `__module__`；顶层包名仅作开发 / 测试态回退。补回归用例覆盖候选优先级（含 Star 类迁移）、registry 入口模块解析与临时 `data/plugins` 布局的真实导入。

### Changed

- **包名推导加固**：不再只依赖 Star 类所在模块，优先使用 AstrBot `StarMetadata.module.__name__`；即使上游把 Star 类从 `main.py` 移到 `core/star.py`，包名仍稳定。真实布局冒烟测试用临时目录构造生产布局，不使用 skipif（CI 守卫禁止 skipped 用例）。

### Upgrade notes

- 无配置变更；升级并重启 AstrBot 后，开启 `memory_retrieval_top_k` 且使用人格过滤的场景将恢复正常记忆召回。

## [2.1.0] - 2026-12-03

新增 Fish Audio S3（`s3-pro` / `s3-pro-free`）独立供应商；S2 免费档 `s2.1-pro-free` 下线。

### Added

- **Fish Audio S3 供应商**（`fish_audio_s3`）：支持 `s3-pro` 与免费档 `s3-pro-free`，默认免费档；沿用共享的 Fish Audio 请求层、鉴权、格式参数、发音词典与音频落盘。
- **S3 控制语法**：方括号情绪/风格（71 个参考标签、自然语言描述、跨句切换）+ 7 个成对局部标签（`<whisper>`、`<emphasis>`、`<soft>`、`<fast>`、`<slow>`、`<stress>`、`<forceful>`）；能力文档覆盖 Markdown 清理、文本归一化、68 种语言四档与单音色限制。
- **S3 请求适配**：默认 `balanced` 延迟；不提供官方明确声明免费档不可用的 `low`（旧配置回退 `balanced`）；不发送服务端已固定/托管的采样与分块参数。
- **四语与测试**：同步简体中文、英文、日文、俄文界面文案、README、ARCHITECTURE；新增 `tests/test_fish_audio_s3.py`，覆盖模型/延迟解析、payload 白名单、标签透传与配置/i18n 对齐。

### Removed

- **S2 免费档 `s2.1-pro-free`**：从配置选项、默认值与 `S2_MODELS` 移除。旧配置命中 `RETIRED_MODELS` 时记录明确错误并返回空结果，由主流程切换下一个供应商；不做静默回退，避免 Fish 官方停用后按付费 `s3-pro` 计费。

### Changed

- **S2 默认模型**：由 `s2.1-pro-free` 改为 `s2.1-pro`；选项收敛为 `s2.1-pro` / `s2-pro`。
- **延迟解析**：新增 `_resolve_latency()` 统一校验；S2 / Drama 3 保持默认 `normal`，S3 默认 `balanced`。
- **配置与文案**：S2 的模型提示改为引导使用 Fish Audio S3 免费档；四语 i18n 新增 S3 模板并更新 S2 提示；S3 模型提示移除价格与「可从 S2 复制」，豆包、S2、S3、Drama 3 的模板 hint 压到 15 字以内。
- **`language` 本地校验**：按官方 `TTSRequest.language` 契约（最长 35 位、字符集 `[A-Za-z0-9_-]`）在 Fish 公共请求层先行校验与过滤，非法值直接拒绝并提示重填，避免越界后上游 400 在用户侧只表现为「没声音」。
- **纯日文提示**：S2 与 Drama 3 的 `language` 工具描述、SubAgent 提示词与 S2 能力文档补充「纯日文（只有汉字、无假名）请传 `ja`」，与 S3 口径对齐。
- **CI 与口径脚注**：GitHub Actions 的 `pytest` job 增加 `ruff check .` 与 `ruff format --check .`，`requirements-tests.txt` 锁定 `ruff==0.15.22`；四语 README 的供应商表补充「语种」列口径脚注（模型官方支持语言总数，S2 13 种 vs S3 68 种四档）。

### Upgrade notes

- 原使用 `s2.1-pro-free` 的配置：请新增 **Fish Audio S3** 供应商并选择 `s3-pro-free`（免费档），或在 S2 供应商中改选 `s2.1-pro`（付费）。
- 新建 S3 供应商时需重新填写 API Key 与音色 ID（可直接从原 S2 配置复制）。

## [2.0.0] - 2026-12-02

**破坏性版本**：删除 AstrBot 4.29 人格解析兼容层，最低支持版本抬至 AstrBot 4.30.0、Python 3.12。旧版 AstrBot 上的人格解析双签名探测与 4 元组归一化全部下线，人格解析直接调用上游正式签名。

### Removed

- **`src/astrbot_compat.py` 兼容层**：删除 `_parameter_names` / `_accepts_conversation_persona_id` / `resolve_current_persona` 及配套的 `tests/test_astrbot_compat.py`。上游 `PersonaManager.resolve_selected_persona` 的正式签名（keyword-only `umo` / `platform_name`、返回 3 元组）已在 4.30.0 落地，无需再按签名探测分支。
- **旧签名调用路径**：`TTSService.get_current_persona` 不再传 `conversation_persona_id`，也不再为兼容旧版从会话管理器取名人格 ID，`conv_mgr` 在该路径上完全不参与。

### Changed

- **最低版本声明**：`metadata.yaml` 的 `astrbot_version` 由 `>=4.24.0` 抬至 `>=4.30.0`，插件版本升至 `v2.0.0`；CI 安装的 AstrBot 运行时由 `4.28.1` 固定为 `4.30.0`。
- **Python 要求**：插件最低 Python 版本对齐 AstrBot 4.30.0 的 `>=3.12`，四语 README 徽标与 `DEVELOPMENT.md` 同步更新。
- **契约测试收紧**：`tests/test_astrbot_contract.py` 现在断言 `conversation_persona_id` **必须不存在**且 `umo` / `platform_name` 为 keyword-only；上游若回退签名，测试立刻变红而不是被兼容层吸收。
- **测试替身收敛**：`conftest.py` 只保留对齐 4.30.0 的 `DummyPersonaManager`（原 `DummyPersonaManagerNew`），删除旧签名替身与旧版回归用例，新增「人格解析不访问会话管理器」断言。

### Upgrade notes

- 升级前请先把 AstrBot 升到 **4.30.0 及以上**、Python 升到 **3.12 及以上**；低于该版本的环境请留在 v1.7.0。
- 本插件不涉及配置项改名或数据迁移，升级后重启 AstrBot 即可。

## [1.7.0] - 2026-11-28

新增火山引擎 Seed TTS 3.0 独立供应商，支持单向流式合成、Inline Tag、119 个语种/方言代码与手动音色复刻；补齐槽位计费说明、复刻语言映射、四语文案和离线回归测试。

### Added

- **Seed TTS 3.0 供应商**（`volcengine_seed_tts_3_0`，模型固定为 `doubao-seed-tts-3.0`）：通过 `POST /api/v3/text-to-speech/{voice_id}/streaming` 实现单向 HTTP 流式合成，支持 `ready`、音频、对齐、完成与错误事件；仅在收到正常完成事件且音频非空时保存结果，异常或提前断开时丢弃不完整音频。
- **Seed 3.0 合成能力**：支持 Inline Tag、`instructions`、语速、音量、音高、相似度增强、方言增强、AIGC 水印与元数据、Markdown 清洗、静音时长和单一码率设置；`language_code` 仅作为 SubAgent Tool 参数，能力说明书提供 `auto` 加 119 个官方语种/方言代码的完整对照。
- **手动音色复刻与查询**：支持已有音色 ID 槽位复用、自定义后付费音色 ID、音频格式/时长/大小校验、PCM 格式校验、复刻状态查询、试听文本与结果复制；查询兼容已有音色和自定义音色的官方双字段请求格式。
- **复刻语言映射**：将官方 119 行语言/方言映射封装为 102 个数值编号选项，中文、粤语和中文方言合并为编号 `0`；自动校验必须提供音源转写文本的语种，以及不支持韵律美化的语种。
- **五个 Seed 复刻高级参数**：支持音源转写文本、韵律美化、试听文本、音频降噪和音量归一化；音量归一化在前端以正向开关呈现，默认开启，并反转下发为官方关闭字段。
- **槽位计费说明与校验**：明确已有音色 ID 复用现有槽位、自定义音色 ID 属于后付费槽位且在首次正式合成时收取槽位费；自定义 ID 必须通过前端确认并同时通过前后端正则校验。
- **官方资源入口**：音色管理新增官方 Seed 3.0 音色列表与音色设计控制台链接，能力说明书提供官方语种代码文档链接。
- **四语文案与测试**：同步简体中文、英文、日文和俄文界面文案，新增流式合成、复刻、查询、语言映射、槽位校验、界面契约与 i18n 漂移测试。

### Changed

- **配置项分层**：Seed 供应商配置、Tool 参数和适配器固定值分开维护；不发送 `voice_type` 及仅适用于通用 V3 复刻的额外字段，语速、音量、音高与合成语言代码仅作为逐次 Tool 参数。
- **复刻语言选项合并**：所有共用官方编号 `0` 的中文、粤语和中文方言合并为一个“中文（含粤语及方言）”选项，合成语言代码仍保留全部独立选项。
- **用户文案去字段化**：前端标签、提示与后端校验错误不再直接展示 API 字段名，改为自然语言说明；不支持的韵律美化选项整项隐藏。
- **音色管理布局**：音色 ID 方式与 ID 输入并排，音频与语种并排，降噪与音量归一化并排，复刻按钮独立一行；修复复选框被全局表单样式撑到选项右上角的问题。
- **配置提示统一**：所有供应商的显示名称提示统一为“用于区分多个相同类型的供应商”，Seed 默认显示名为不含“豆包”的 `Seed TTS 3.0`。

### Fixed

- **流式响应边界**：正确处理跨网络分片拆分或合并的 JSONL 记录，避免音频事件丢失或重复解析。
- **不完整音频落盘**：无效 Base64、API 错误事件、提前 EOF 和异常完成事件不再被当作成功，部分音频不会写入最终文件。
- **复刻语言能力边界**：后端按官方数值编号校验音源转写文本和韵律美化；前端隐藏不支持韵律美化的选项，并保留编号 `0` 中标准中文与粤语/方言的说明。
- **查询与结果操作**：复刻结果优先使用服务端返回的音色 ID 进行状态查询和试听，避免继续使用提交前的输入值。

## [1.6.0] - 2026-11-27

新增 Fish Audio Drama 3 独立供应商与公共请求层，完善自然语言导演指令、音效停顿和局部标签支持，并清理无依据的 Fish Audio 参数限制。

### Added

- **Fish Audio Drama 3 供应商**（`fish_audio_drama_3`，模型固定为 `drama-3`）：新增独立适配器与能力说明书，支持方括号自然语言导演指令、音效/停顿、7 个局部成对标签和实验性局部语言切换，使用单一 `reference_id` 音色；同步四语配置文案、README、架构与开发文档，并补充离线回归测试。

### Changed

- **Fish Audio 公共请求层**：将 S2 的 `/v1/tts` 请求、Bearer 鉴权、模型头、格式编码、代理、错误处理和音频保存抽到 `_fish_audio.py`，S2 与 Drama 3 共享；Drama 3 不发送仅适用于 S2 家族的 `normalize_loudness`。
- **Fish Audio S2 表达指引**：明确方括号支持自然语言描述而非固定标签集，逐项列出 71 个官方参考标签，补充音效与停顿标记的位置说明，并移除“中文必须使用英文标记”的无依据表述。
- **Fish Audio 参数约束清理**：移除无依据的 ±20 dB 音量裁剪和 `language` 长度说明，音量原样下发；Drama 3 固定 `SUPPORTED_MODELS = ("drama-3",)`，S2 模型常量更名为 `S2_MODELS`，语速边界抽为 `MIN_SPEED` / `MAX_SPEED`，并补充 S2 与 Drama 3 的 `normalize_loudness` 请求断言。

## [1.5.0] - 2026-11-24

引入通用 Base64 参考音频缓存器，统一百炼音频生成与小米 MiMo 的缓存、淘汰与超限处理；参考音频准备（ffprobe / pydub / 大文件落盘）移出事件循环；工具参数契约真正落到运行时；统一 seed 语义与业务错误码判定。本版为次版本，含行为变更，**升级前请阅读文末 Upgrade notes**。

### Added

- **通用 Base64 缓存器 `Base64FileCache`**（`providers/utils/audio.py`）：封装「音频文件 → Base64 文本」的磁盘缓存。键由「源文件路径摘要 + mtime + size + 键版本 `v2`」与适配器提供的业务参数（时长上限、裁剪余量、大小上限）共同构成，参数变化自动失效。写入采用同目录临时文件 + `os.replace` 原子替换，进程中断不会留下半截缓存被命中；读取时做轻量完整性校验（严格 Base64 解码），坏文件删除后重新编码；每次写入按 mtime 保留最近 20 条，并顺手清理旧键格式（无 `v2` 段）的遗留文件。清理只作用于 `<plugin_data>/cache/<provider>/` 顶层的 `*.b64`，不递归、不触碰用户上传目录。
- **`tool_extra_fields()` 动态字段声明**（`providers/base.py`）：供「工具 schema 随运行时状态变化」的适配器返回当前字段集合；Eleven 在 `use_audio_effects` 开启且 audio_effects catalog 就绪时返回静态字段与 6 个动态字段的并集，契约测试统一改用该方法断言，不再假覆盖。
- **`ensure_voice_sample_ready()` 异步钩子**（`providers/base.py`）：参考音频预编码的异步入口，基类默认无操作；百炼音频生成与 MiMo voiceclone 覆写后在 `asyncio.to_thread` 中执行同步重活。
- **`has_business_error()`**（`providers/utils/http.py`）：HTTP 200 响应体的业务错误判定，数值 / 字符串 / 布尔分别处理。
- **回归测试补齐**：缓存键含 max/margin/bytes 且无 `trim`/`raw` 冗余标记、seed 缺键与字符串数字归一、成功码 `0`/`"0"`/`200`/`"200"` 与 `bool` code、缓存 LRU 淘汰与旧键清理、坏缓存删除后重编码、原子写不产生半截文件、缓存命中零时长探测、未声明工具参数被丢弃。

### Changed

- **参考音频准备移出事件循环**：`_prepare_voice_sample` 中的 ffprobe / pydub 时长探测、截断与大文件读写，改由 `ensure_voice_sample_ready()` 经 `asyncio.to_thread` 执行；`__init__` 只保留廉价工作（路径解析与格式白名单，路径越权仍在此报错）。`tts_service` 在构建工具 schema 与 SubAgent 提示词**之前**调用该钩子，保证「有 / 无参考音频」两份能力说明书与实际请求一致。
- **缓存命中零探测**：百炼音频生成改为「先算键查缓存、再决定是否干活」，命中缓存时不再调用 `get_audio_duration()`（不产生 ffprobe / pydub 子进程）、不重新读源文件；缓存键去掉冗余的 `trim` / `raw` 标记 —— 产物只取决于「源文件状态 + 业务参数」。
- **seed 语义按供应商区分**：百炼音频生成在 `seed` 为 `-1`、缺键或越界（超出 0~65535）时，一律本地随机一个 0~65535 的值下发（字符串数字走 `_as_int` 归一）；Eleven 仍为「取值域 0~4294967295，`-1` / 缺键 / 越界表示**不下发**、由服务端随机」。两者语义差异已在各自代码注释中写明，不再笼统宣称「与其他供应商一致」。
- **工具契约落到运行时**：`_handle_enhance_tool` 只接受 `TOOL_PROMPT_FIELD ∪ tool_extra_fields()`，其余入参一律丢弃（既不进入 `sanitize_params`，也不参与校验），避免 SubAgent 记忆到其他供应商的字段名时漏进适配器内部。
- **MiMo 参考音频超限改为自动截断**：原实现超过 10MB 直接抛错，现与百炼音频生成的处理一致——按时长比例估算目标时长自动截断（最多两轮）并提示，仅当无法读取时长或截断后仍超限时才 warning 提交。MiMo 只限制大小、无时长约束，截断是天然可行的兜底。
- **MiMo 缓存迁移**：voiceclone 样本改走通用缓存器，与百炼音频生成共享原子写、键版本化与 LRU 淘汰能力，缓存键补齐裁剪余量参数。
- **工具契约测试收紧**：改为按适配器声明的额外字段校验，并断言声明与工具 schema 一致，防止白名单放宽或声明漂移。

### Fixed

- **成功码误判**：响应中 `code` 为 `0` / `"0"` / `200` / `"200"` 时不再被当作业务错误而短路请求。真正的 bug 是**字符串** `"0"`——它是 truthy，按真值判断会把成功响应误判为错误；数值 `0` 本就 falsy，不会触发该分支。同时 `code: false` 不再因 `False == 0` 落进成功码集合被当成成功（bool 不参与数值比较）。
- **缓存键纳入全部约束参数**：百炼音频生成的缓存键补齐大小上限，MiMo 补齐裁剪余量，调参后不再命中陈旧缓存。
- **缓存原子写**：两处参考音频缓存均由缓存器原子写入，不再出现半截 `.b64` 被永久命中；命中时若发现内容损坏会自动删除并重新编码。
- **文件规范**：`providers/utils/audio.py`、`providers/base.py` 末尾补齐换行。

### Upgrade notes

- **seed 语义变化**：百炼音频生成的 `seed = -1`（以及缺键、越界值）现在解释为「本地随机 0~65535」；此前缺键时不下发 seed，由服务端固定使用默认值 `42`。若你依赖「同一提示词结果固定」，请显式配置 0~65535 的固定种子；Eleven 的 `-1` 仍是「不下发」，不受本次变更影响。
- **缓存键格式变化**：参考音频缓存键新增 `v2` 段并调整业务参数，升级后首次合成会重新编码一次并写入新键，旧键文件在本次写入时自动清理（`<plugin_data>/cache/qwen_audio_3_1_tts_next/` 与 `<plugin_data>/cache/mimo_voiceclone/`），不会误命中旧规则下的缓存。
- **未声明的工具参数会被丢弃**：`tts_enhance` 现在严格按适配器声明过滤入参。若你自定义过提示词、让 SubAgent 传其他字段，这些字段会被丢弃并在日志中留下 warning。Eleven 的 6 个 audio_effects 字段仍只在 `use_audio_effects` 开启且目录已就绪时可用。
- **参考音频准备改为异步**：`ProviderFactory.get_adapter()` 不再在构造时编码参考音频。若你的自定义代码直接实例化适配器并调用 `call_api`，适配器内部会幂等补做；若直接读取 `adapter._voice_data_url`，需先 `await adapter.ensure_voice_sample_ready()`。

## [1.4.0] - 2026-11-23

新增百炼「音频生成」供应商，带来与传统 TTS 不同的生成式声音场景能力，并完成工具分层、参考音频校验与全供应商文案统一。

### Added

- **百炼音频生成供应商**（`qwen_audio_3_1_tts_next`，模型 `qwen-audio-3.1-tts-next`）：单说话人音频生成适配器，一次产出语音、音效与环境音，可构建完整声音场景。请求体以 `text_prompt` 为核心、参考音频走 `input.references[].audio_data`（Base64 data URI），与标准 TTS 的 `text` + 音色 ID 体系不同，因此采用独立适配器实现。配套配置模板、四语文案与能力说明书。
- **参考音频文件管理**：沿用 MiMo 的思路，通过配置页 `type: file` 字段上传参考音频（wav/mp3/ogg），后端读取、Base64 编码并按「路径 + mtime + 大小」缓存；路径穿越校验、30 秒 / 10MB 限制齐备，超限自动截断并给出提示，不阻断合成。
- **按参考音频状态切换的能力说明书**：有参考音频时要求固定用 `@voice1` 指代说话人；无参考音频时要求以文字写明人物身份与音色、不使用 `@voiceN`。SubAgent 依当前配置读取对应说明，避免提示词与音频槽位不匹配。
- **通用音频工具增强**：`get_audio_duration()` 在 ffprobe 之外增加 pydub 兜底（WAV 走标准库后端、无需 ffmpeg）；`AudioConstraints` 新增百炼音频生成的 30 秒约束常量。

### Changed

- **工具参数分层**：该供应商的 `tts_enhance` 工具以 `text_prompt` 为主字段（SubAgent 直接产出完整提示词，不再拆分台词与指令），`volume` / `rate` 作为可选演绎参数逐次决定，未填则由服务端使用默认值。基类新增 `TOOL_PROMPT_FIELD` 声明，契约测试据此校验各供应商的主字段，其他供应商行为不变。
- **随机种子**：`seed = -1` 时在本地生成随机值下发，避免固定使用服务端默认值导致同一提示词结果恒定；配置页仅说明「每次随机生成」。
- **UI 文案统一**：所有供应商的人格配置 hint 统一为同一句；模板名称按供应商命名规范调整；配置提示中的服务端内部实现细节与数值已移除，仅保留面向用户的作用说明。四语同步。

### Fixed

- **时长读取在无 ffmpeg 环境的降级**：WAV 参考音频此前因只依赖 ffprobe 而无法读取时长、跳过自动截断；现在由 pydub 兜底，32 秒 WAV 可准确读到时长并截断至 29.5 秒。MP3/OGG 仍需 ffmpeg，读不到时给出明确提示并保持大小校验。
- **参考音频超限不再直接拒绝**：时长或编码后大小超限时自动截断并打 warning；截断产物写入缓存目录，不污染用户上传目录；仍超限则交给服务端判定并给出排查提示。

## [1.3.1] - 2026-11-20

对齐阿里云百炼最新 TTS 文档，补齐 Markdown 清洗开关，修正采样率与 AIGC 标识的能力边界，并同步四语配置文案。

### Added

- **百炼 `enable_markdown_filter` 工具参数**：Qwen Audio 3.0 / 3.1 与 CosyVoice 3.5 三个适配器的 `tts_enhance` 工具 schema 新增布尔开关，由 SubAgent 依文本是否含 Markdown 自行决定是否开启；开启后服务端在合成前将表格 / 链接等结构转为适合朗读的文本。全链路贯通 schema 暴露 → 参数校验 → 清洗 → 请求 payload，仅显式传值时才带上该字段。基类新增 `_as_bool` 兼容 LLM 可能返回的字符串形式（`true/false`、`1/0`、`yes/no`）。对应能力说明书与 design 文档共 6 份同步更新。

### Changed

- **AIGC 配置项显示逻辑**：`aigc_propagator` / `aigc_propagate_id` 新增 `condition: {enable_aigc_tag: true}`，仅在总开关打开时显示；Qwen 3.0 / 3.1 的 hint 补充 pcm 格式不支持说明。
- **配置文案四语同步**：上述采样率与 AIGC 变更同步至 zh-CN / en-US / ja-JP / ru-RU 四份 i18n；新增测试校验 schema 中带 hint 的字段在四语包中均有对应译文，防止非中文用户回退到中文原文。

### Fixed

- **OPUS 采样率越界兜底**：`sample_rate` 补齐文档支持的 12000 档；OPUS 格式仅接受 8000/12000/16000/24000/48000，选择其他档位时后端自动回退到 24000，避免非法组合触发百炼 API 报错。采样率统一取自 `sample_rate` 单一字段。
- **AIGC 标识支持范围**：移除 CosyVoice 3.5 的 AIGC 配置项（该模型不支持），并在适配器层关闭标识能力以忽略旧配置残留；pcm 格式下强制不向 API 传递 AIGC 相关字段。

## [1.3.0] - 2026-11-19

### Added

- **StepFun StepAudio 3 TTS 供应商**（`stepfun_stepaudio_3_tts`）：新增阶跃星辰 StepAudio 3 非流式语音合成适配器（模型 `stepaudio-3-tts`），配套配置模板、四语文案与能力说明书 `providers/docs/stepfun_stepaudio_3_tts.md`。工具 schema 暴露 `text` / `instruction` / `speed` / `volume` / `text_normalization`；情绪由 `instruction` 全局指令与文本内联 `()` 指令控制（括号内内容默认不发音，适配器不静默删除）。配置项仅保留必要项，语气 / 语速 / 归一化不走配置默认值。
- **StepFun 官方音色预览页（只读）**：新增管理页组件，进场拉取一次官方音色并走 60s 缓存。系统音色表展示 `voice-name` / Voice ID / `voice-description` / `recommended_scene` 全字段（推荐场景拆为标签，空值显示占位符），支持复制 ID 与复用公共弹层试听；已复刻音色单独成表置于系统音色之上、无数据则整块隐藏；设计 / 克隆音色给出官方 playground 外链指引，插件内不做写操作。
- **AstrBot 人格解析兼容层**：新增 `src/astrbot_compat.py`，运行时探测 `PersonaManager.resolve_selected_persona` 签名，同时兼容上游旧版（第三参数 `conversation_persona_id` + 4 元组返回）与新版（已移除该参数 + 3 元组返回）；旧版才访问会话管理器取值，新版不触碰。上游正式版发布后仅需删除旧分支并声明最低版本。

### Fixed

- **上游签名漂移导致的运行时 `TypeError`**：`tts_service.py` 的人格解析改走兼容层，避免在新版 AstrBot（已移除 `conversation_persona_id`）上手动传参抛错；契约测试改为校验共有参数 keyword-only、第三参数按版本有无。
- **单供应商 `id=0` 导致页面不加载 / 操作入口失效**：供应商 `id` 取自 providers 数组索引，单条配置时为 `0`（JS falsy）。StepFun 音色预览页，以及 MiniMax 直连 / 百炼 MiniMax 两个子页面的音色与文件列表加载、上传、克隆、设计、进场与标签切换等入口原先用真值判断 `entry_id` 会直接 return，页面永远为空；统一改为 null/undefined 判断（`hasEntry()`）。新增 `tests/entryIdZeroGuard.test.mjs` 源码断言防止真值判断回归。

## [1.2.0] - 2026-11-14

### Added

- **四语种 UI 本地化（zh / en / ja / ru）**：TTS Studio 全部前端组件接入 `useComponentI18n` 组合式函数与 `bridge.t()` 回退链，新增 `.astrbot-plugin/i18n/{zh-CN,en-US,ja-JP,ru-RU}.json` 四份语言包（各 365 个 `components` 键，键集合完全一致）。覆盖管理页、音色预览 / 删除模态框、百炼 Qwen 3.0 / 3.1 TTS，以及 **MiniMax 直连**（`components/minimax_speech_2_8.js`）与 **百炼 MiniMax**（`components/bailian_minimax_speech_2_8.js`）两个子页面；`language_boost` 下拉（约 40 项语言 / 方言）按 locale 动态生成全量翻译，`validateText` 改为 i18n 感知。
- **三语文档**：新增英文 `docs/en/README.md` 与俄文 `docs/ru/README.md`；中文 README 与版本徽标同步更新至 v1.2.0。
- **本地化试听样例池**：`voice_preview_modal.js` 按 locale 提供多语言试听文本，并移除了过于正式 / 书面化的样例（如「恭喜你顺利完成本次任务…」），让情感更自然。
- **Fish Audio `language` 规范化说明补全**：`fish_audio_s2.py` 的 `tts_enhance` 工具 `language` 字段描述与 SubAgent 提示词，以及 `providers/docs/fish_audio_s2.md` 说明书，补全文语规范化语义——`sv`（瑞典语）、`ms`（马来语）现已按规则读数字/日期/单位、`id`（印尼语）属「无规则」标签不规范化；并写明字段约束（≤35 字符、仅字母/数字/`-`/`_`）与**马来语/印尼语坑**（纯马来语无论长短都显式传 `ms`，自动检测对较长马来语句子会漏检）。接口层未变，本适配器早已将该字段自行注入 `/v1/tts` 请求体。

### Fixed

- **参考链接分隔符本地化**：修复系统音色参考链接之间硬编码中文顿号 `、`（en / ru 下残留中文）的问题，改为 `sysVoiceSep` 键按 locale 取 `、` / `, `。
- **公网音频 URL placeholder 本地化**：修复百炼 MiniMax 子页面 `placeholder` 硬编码中文「例如：」，改为 `blmmUrlPlaceholder` 键。


## [1.1.0] - 2026-11-10

前端音色列表增加缓存：切换标签页 / 视图时复用上一次结果，避免重复请求 `/voice/list`；创建 / 删除 / 预览激活 / 手动刷新等变更操作强制回源。

### Added

- **音色列表前端缓存**：新增 `pages/tts_studio/composables/useVoiceListCache.js`（模块级单例，以 `entry_id + 请求参数` 为键）。切换供应商 tab / 顶层视图导致的组件重新挂载改为命中缓存、跳过网络请求；`fetchVoices` / `fetchVoiceList` 新增 `force` 参数，创建、删除、预览激活与手动刷新按钮传入 `force: true` 强制回源并覆盖缓存。覆盖 `common/bailian_speech_synthesizer.js`（百炼 Qwen 3.0 / 3.1 / Cosyvoice）、`components/minimax_speech_2_8.js`、`components/bailian_minimax_speech_2_8.js`。
- **缓存单测**：新增 `tests/useVoiceListCache.test.mjs`（`node --test`，5 例覆盖命中、跨 entry 隔离、百炼与 MiniMax 列表不串味等）。

## [1.0.0] - 2026-11-07

首个稳定里程碑：将分散的管理体验整合为统一单页应用，并把合成记录存储迁移到 AstrBot 官方 KV。

### Added

- **统一管理页 `pages/tts_studio`（合并音色管理与合成记录）**：原独立的「音色管理页 `pages/tts_manager`」与「合成记录页 `pages/synthesis_records`」合并为单一单页应用；左栏切换「音色管理 / 合成记录」两个视图，一次进入即可同时管理音色与回放历史，无需在两页间跳转。
- **合成记录功能（首次发布）**：每次 TTS 合成（聊天语音 / 音色预览 / 设计试听 / Agent 主动发送）均落盘为一条记录；管理页内可回放音频、查看元数据（来源 / 供应商 / 时间 / 文本 / 格式 / 时长 / 体积 / 增强参数 / 配置快照）并支持单条删除与一键清空。新增后端路由 `/<name>/synthesis-records`（列表）、`/synthesis-records/audio`、`/synthesis-records/delete`、`/synthesis-records/clear`、`/synthesis-records/record`（前端回传试听音频）。
- **合成记录存储迁移至 AstrBot 官方 KV**：新增 `src/synthesis_store.py`（`SynthesisRecordStore`），元数据存于官方 KV 单 key `synthesis_index`（按插件命名空间自动隔离），音频二进制落 `plugin_data/synthesis_records/`；全部写入经 `asyncio.Lock` 串行化，删除 / 取音频复用安全文件名白名单防路径穿越；新增配置项 `synthesis_record_max`（0 或负数关闭落盘；正整数保留最近 N 份；默认 50；**不支持「不限制」**，以避免无上限占满磁盘）控制保留策略。新增单元测试 `tests/test_synthesis_store.py` 与 `tests/test_synthesis_routes.py`。

### Changed

- **管理页渐进式渲染（外壳先行）**：移除顶层单一 `loading` 闸门，改为各视图独立的 `managerLoading` / `recordsLoading`；左栏与全局音量条立即渲染，表单 / 列表待各自数据就绪后局部刷新，消除整页白屏等待。
- **修复加载期未编译模板闪现（FOUC）**：新增 `[v-cloak]{display:none}` 与挂载前的静态 `#boot-loader` 占位（挂载后由 `app.js` 移除），消除 ES 模块加载期间裸 `{{ }}` 模板短暂暴露、且模态框 / 通知条一并闪动的问题；同时移除 `.global-volume-bar` 与 `.page-content` 在加载期的 `content-fade-in` 动画。
- **合成记录卡片视觉统一**：`.record-card` 背景改用 `rgba(var(--bg-rgb), 0.6)`，与既有半透明设计语言一致。
- 文档同步：README（中 / 英）与 `docs/zh` 架构、开发指南的版本徽标及 `pages/tts_manager` 路径引用统一更新为 `pages/tts_studio`。
- **后端 Web 路由按职责拆分**：原 755 行的 `main._register_routes` 巨型方法拆分为 `src/routes/` 下的 `voice`（供应商列表 + 音色 CRUD + 预览）、`file`（音频上传 + 供应商文件管理）、`kv`（通用键值存储）、`records`（合成记录管理 + 管理页背景图）四个 `register_*(plugin)`；`main._register_routes` 退化为依次调用这四个函数，`main.py` 由 1129 行降至约 250 行。
- **供应商适配器可选能力 mixin 化**：原 `TTSProviderAdapter` 内「音色管理」「供应商文件管理」两类可选方法抽离为 `providers/mixins.py` 的 `VoiceManageable` / `FileManageable`（默认抛 `NotImplementedError`）；核心基类只保留全部适配器共享的合成 / 参数校验 / 能力文档 / 工具构建契约，让「不支持」成为结构上的能力缺失；路由侧统一用 `hasattr` 检测并返回 501，与显式 `NotImplementedError` 语义一致。
- **前后端供应商注册对齐**：后端 `/providers` 现作为「单一数据源」回传每个供应商的 `display_name`（取自各适配器 `DISPLAY_NAME`）、`capabilities`（是否支持音色管理 / 文件管理，由 mixin 继承关系推导）与 `ui_component`（= `template_key`）。前端展示名已改读后端字段；音色管理视图的 tab 可见性现亦由 `capabilities.voice_management` 驱动（不再依赖 `componentMap` 硬编码），消除「后端新增 `VoiceManageable` 供应商、前端 tab 栏不显示」的漂移。前端 `componentMap` 仅保留为「`template_key` → Vue 组件」的解析映射（属前端关切）。

### Removed

- **`pages/tts_manager/`**：已被统一 `pages/tts_studio` 取代（经 git 重命名保留历史，不再作为独立页面维护）。
- **合成记录本地 JSON 索引方案**：元数据统一改为官方 KV 存储层，旧 JSON 索引不再读取。
- **调试开关 `log_enhanced_params`（打印增强参数到日志）**：合成记录已持久化增强参数，该开关冗余，已从代码 / 配置 schema / 文档 / 测试一并移除。

### Fixed

- **合成记录落盘不再阻塞 TTS 主链路**：落盘改为后台任务（调用方 `asyncio.create_task` 即返回），且音频文件用 `shutil.copyfile` 直接拷贝、音频时长探测经 `asyncio.to_thread` 卸载到线程，消除了「先 `read_bytes` 读回内存再 `write_bytes` 写回」的双倍磁盘 IO 与事件循环阻塞。
- **KV 索引与磁盘音频对账**：新增 `SynthesisRecordStore.reconcile()`，插件激活时清理磁盘孤儿音频文件（存在但未被索引引用）与指向缺失文件的悬挂索引项；同时 KV 索引写回失败时回滚刚写入的音频文件，避免历史/异常场景下孤儿文件累积占满磁盘。
- **统一 `synthesis_record_max` 语义**：负数（含 `-1`）现在统一视为「关闭落盘」（配置读取与 `set_max_records` 均钳为 0），彻底移除「-1 不限制」的歧义，避免无上限占满磁盘。
- **音色管理默认 tab / 切换兜底（防整页空白，P3）**：`fetchProviders` 默认选中的 tab 由 `visibleGroups.value[0]` 改为「既有后端 `voice_management` 能力、又在前端 `componentMap` 注册了组件」的第一个供应商（经 `firstUsableTab` 挑选）；`switchTab` 新增 `if (!comp) return` 拦截未注册组件的 tab。避免「后端新增 `VoiceManageable` 供应商、但前端尚未注册组件」时，整页音色管理视图落到空白组件。tab 筛选 / 默认选中逻辑抽到新增纯函数模块 `pages/tts_studio/voiceTabs.js`（`selectVoiceTabs` / `firstUsableTab`，与 Vue 解耦），并补 `tests/voiceTabs.test.mjs`（`node --test`、浏览器无关、6 例含 P3 回归），填补此前前端 JS 零测试覆盖的缺口。

## [0.6.0] - 2026-11-03

### Added

- **ElevenLabs v4 / v4 Turbo TTS 供应商**：新增对 ElevenLabs 的支持。合成走 `POST /v1/text-to-speech/{voice_id}`（非流式 convert），鉴权用 `xi-api-key` 请求头（**非** Bearer）；默认模型显式传 `eleven_v4`（覆盖 ElevenLabs 平台默认的多语 `eleven_multilingual_v2`），可选 `eleven_v4_turbo`。情绪/风格用文本内联方括号标签（如 `[whispering]`、`[excited][laughing]`、`[warm and happy]`），专有名词用 `/IPA/` 标注发音，停顿用标点、短句或 `[short pause]`/`[long pause]` 控制。
- **`output_format` 拆分为编码 + 采样率/码率（condition 联动）**：配置项 `output_codec` 选 `mp3` / `wav` / `opus`（仅容器格式，裸 PCM/ulaw/alaw 因 Record 无法播放已不暴露），按所选编码条件显示对应采样率/码率子项（mp3 采样率 22050/24000/44100 + 码率 32~192；wav 采样率 8k~48k；opus 固定 48k + 码率 32~192）；脏数据回落白名单内默认值。
- **`voice_settings` 全部落配置**：`stability`、`similarity_boost`、`use_speaker_boost`；其余配置项含 `base_url`、`proxy`、`timeout`、`language_code`、`apply_text_normalization`(auto/on/off)、`seed`（>0 才发送）、`enable_logging`（零留存开关，仅企业版可用）、`use_pvc_as_ivc`（PVC 转 IVC）。
- **发音词典 `pronunciation_dictionary_locators`**：`use_pronunciation_dictionary` 开关，开启后显示 `pronunciation_dictionary_id` + `pronunciation_dictionary_version`（按 ElevenLabs 引用形式 `[{pronunciation_dictionary_id, version_id}]` 发送），仿 Fish Audio 交互。
- **音频效果 `audio_effects`（catalog 动态拉取）**：`use_audio_effects` 开关；开启后每次合成**按 `catalog_fetch_timeout` 有界等待** `GET /v1/audio-effects/catalog` 就绪（类级缓存，TTL 见 `catalog_ttl`，带代理），同一账号/区域只打一次 API。等到则 `get_tool_schema` / SubAgent 提示词据此动态生成 `filter_preset_id` / `environment_id` / `background_noise_id` 枚举及 `distance` / `send_level` / `pan` 数值参数；**等不到则本次不暴露 audio_effects 参数**，但预热任务不取消、继续在后台完成并写入类级缓存，**后续合成可命中**（解决「两次合成间隔超过 TTL 导致音频效果永不出现」的问题）。预热成功、缓存命中时参数才出现；拉取失败（缺 Key / 网络异常 / 结构异常）仅告警并跳过，全程优雅降级，绝不阻塞 TTS。
- **`language_code` 双通道（配置项 + 工具参数）**：新增配置项 `language_code`（ElevenLabs 语言代码，自由文本，留空用音色/平台默认）；同时 `language_code` 也是 `tts_enhance` 工具参数，SubAgent 可按消息切换语言、优先于配置默认；模型不支持的代码由 ElevenLabs 静默忽略（非固定枚举，官方为自由字符串）。
- **audio_effects 目录拉取超时与缓存时长可配置**：`use_audio_effects` 开启时新增 `catalog_fetch_timeout`（**合成时等待目录就绪的超时上限**，默认 5s）与 `catalog_ttl`（目录缓存时长，默认 300s）两个配置项，且仅在该开关开启时显示；非法 / 零 / 负值回退到默认值，预热拉取与缓存命中判断据此动态取用，不影响合成主流程。
- **audio_effects 下架 / 无效 ID 优雅降级**：TTL 窗口内被下架的 effect ID 会在合成时触发 ElevenLabs 返回 404（错误体 `param` 指明 `audio_effects` 字段）。`call_api` 现新增一层降级——仅当 HTTP 404 且错误体 `param` 字段指向 `audio_effects` 时（按 `param` 精确匹配而非全串扫描，避免 `voice_id` 404 的 `msg` 偶然提到 `audio_effects` 被误判为 effect 错误而多发一次重试），自动剥除 `audio_effects` 并重试一次（用户仍拿到干净语音，只是不带效果），同时失效该类 catalog 缓存以便下次合成重新拉取修正后的目录；429（限流）/ 422（通用校验）/ 400（格式不支持，本适配器不触发）以及非 effect 的 404（如 `voice_id` 无效）一律不重试，避免误伤与死循环。
- 新增能力说明书 `providers/docs/elevenlabs_v4.md`（情绪标签参考、IPA 与停顿用法、音频效果调用指引、支持语言清单），随 SubAgent 系统提示注入；新增单元测试 `tests/test_elevenlabs_v4.py`（自动发现、文档齐备、工具契约、参数清洗、output_format 组合、catalog 类级缓存/异步预热/失败降级、audio_effects 下架无效 ID 优雅降级、audio_effects 组装与动态提示注入、language_code 自由文本与工具参数优先于配置、call_api 落盘/缺 Key/带效果与发音词典/enable_logging 走 query/voice_settings 越界夹紧，共 59 例全过）。

## [0.5.0] - 2026-10-30

### Added

- **Fish Audio S2 系列 TTS 供应商**：新增对 Fish Audio S2 / S2-Pro（`s2.1-pro`、`s2.1-pro-free`、`s2-pro`）的支持。合成走 `POST /v1/tts` 端点，`model` 置于请求头、`Authorization: Bearer` 鉴权，成功返回二进制音频（按 `format` 落盘），错误返回 JSON（解析 `message`/`reason` 后降级）。情绪与风格控制采用文本内联方括号标记（如 `[happy]`、`[warm and happy]`），支持 64+ 种情绪 / 语调 / 音效标记与自然语言描述，可跨句自由改变情绪、长段落无需拆分；不在配置层单独提供情绪字段。工具 schema 暴露 `text`（必填）、`speed`（0.5~2.0）、`volume`（dB）、`language`（BCP-47，仅影响数字 / 日期口语化读法）；配置项覆盖 `format` 及对应编码参数（`mp3_bitrate` / `sample_rate` / `opus_bitrate` 按格式条件显示）、`latency`、`normalize`、`timeout`、`proxy`、采样等引擎参数（`temperature` / `top_p` / `repetition_penalty` / `chunk_length` 等，建议保持默认）、`reference_id`（Voice Library 模型 ID，留空用默认音色），以及发音词典开关（`use_pronunciation_dictionary` 开启后显示 `id` + `version`，按平台引用形式 `[{"id":..., "version":...}]` 发送）。新增能力说明书 `providers/docs/fish_audio_s2.md`（完整情绪参考、放置规则、组合 / 过渡 / 背景效果、强度修饰符、最佳实践与常见用例），随 SubAgent 系统提示注入；新增单元测试 `tests/test_fish_audio_s2.py`（自动发现、工具契约、参数清洗、prosody 构造、格式相关编码参数、发音词典、模型回退与 HTTP 错误处理，18 例全过）。

## [0.4.0] - 2026-10-29

### Added

- **Google Gemini 3.8 Flash TTS 供应商**：新增对 Gemini Developer API 的支持。合成走 `/interactions` 端点，支持 `speech_metadata.style` 风格控制与文本内联声音标记（如 `<laugh>`、`<sigh>`）；预置音色（Kore/Zephyr/Puck 等）与自定义 / 设计 / 复刻返回的 `voice_...` ID 统一填入「音色 ID」配置项。语音设计与复刻建议在 Google AI Studio（https://aistudio.google.com/generate-speech）完成，将返回的 `voice_...` ID 粘贴到「音色 ID」即可，无需面板内操作。新增 `proxy` 配置项用于填写访问 Google API 的代理地址（访问 Google 被墙时必需，留空则直连）。

## [0.3.14] - 2026-10-26

### Added

- **长期记忆检索（LivingMemory）**：合成语音前可调用同实例的 LivingMemory 召回相关长期记忆，作为上下文注入 SubAgent，使其能够结合用户稳定的语音偏好 / 对话背景判断语音风格。新增配置组 `memory_retrieval_*`：`memory_retrieval_top_k`（单次召回条数，默认 `0` 即关闭）、`memory_retrieval_query_strategy`（关键词来源，可选 `user_message` 用待合成文本 / `prefix` 用固定前缀）、`memory_retrieval_prefix`（固定检索前缀，仅在 `prefix` 策略下显示并生效）。检索全程优雅降级——LivingMemory 未安装、引擎未就绪（缺 Embedding Provider）或调用异常时静默跳过，绝不阻塞 TTS 合成；需在 AstrBot 同实例安装并启用 LivingMemory 且配置向量嵌入模型后方能生效。

### Fixed

- **群聊 `memory_scope_mode=user` 长期记忆静默失效**：群聊时 `unified_msg_origin` 仅含群 ID，桥接层原先无法取到真实发送者，导致 `user` 作用域 / 白名单退化成群 umo 而检索不到记忆（功能白开、非串号）。现从事件对象取真实 `sender_id` 透传到作用域与白名单解析，群聊下 `user` 模式与按发送者白名单均可正确命中。同时收敛检索缓存（`OrderedDict` LRU 封顶 64 条 + 600s TTL，缓存键纳入 `top_k`），并补全 LivingMemory `config_manager` 缺失时的优雅降级。

## [0.3.13] - 2026-10-23

### Changed

- **百炼 Qwen Audio 3.1 TTS 放开 `plus` 模型版本**：适配阿里云百炼文档变更（`qwen-audio-3.1-tts-plus` 已上线，与 3.0-plus 同级，支持 instruction 指令、情感与富语言标签，复刻 / 设计音色均可用）。前端 `availableModels` 由 `['flash']` 改为 `['flash', 'plus']`，配置 schema 的 `model` 选项同步放开（默认仍为 `flash`），与 3.0 提供商保持一致。后端 `call_api` / `create_voice` / `_extract_model_from_voice_id` 本就以 `flash`/`plus` 后缀统一拼装目标模型，本次仅解除前端与配置层对 `plus` 的隐藏；复刻 / 设计的 `target_model` 与合成 `model` 一致性校验不受影响。注意：3.1-plus 响应虽返回 `input_tokens`/`output_tokens`/`total_tokens`，但计费口径按**字符**而非 token（与 3.1-flash 不同）；本插件当前不解析用量字段，故无计费误判风险，若后续接入用量统计须按模型名映射计费方式，不可依赖字段存在性判断。

- **复刻 / 设计音色改为前端轮询审核进度，后端创建即返回初始状态**：`/voice/create` 不再阻塞等待部署，创建即返回 `voice_id` 与初始状态 `DEPLOYING`（无 `wait` 参数，无最长 120s 阻塞）。新增 `POST /voice/query` 路由（仅转发到适配器的 `query_voice`，适配器未实现时返回 501，不耦合任何供应商特有逻辑）。前端 `cloneFromFile` / `createFromDesign` 据此实时展示「上传音频中 → 提交请求 → 等待审核中 → 审核通过 / 审核未通过」阶段，并在音色列表即时落出新建音色行、按真实状态更新；设计模式审核通过后才打开预览模态框。轮询每 3s 一次、上限约 125s，组件卸载即清理定时器。非百炼供应商（不返回 `status` 或不支持查询）沿用原行为，创建成功后按原逻辑刷新列表。

### Fixed

- **前端轮询的 501 分支此前为死代码**：`pollVoiceStatus` 原先依赖 `e.response.status` 判断供应商不支持，但 AstrBot 桥接失败时只 `reject` 一个裸 `Error`（无 `response` 属性），所以该分支永不触发——遇到「供应商不支持查询」时前端会盲目重试到 125s 才误报「审核超时」。改为按 `e.message` 匹配后端 501 文案（含「不支持查询音色状态」），正确上浮「不支持进度查询」提示（callbacks.onUnsupported 早已在两端接线，仅此前无路触达）。

- **`pollState` 共享单例改为每轮独立令牌**：`pollState`（`{ active, timer }`）原先由复刻与设计两条链路共用，并发时可能互相踩掉对方的定时器、或先发的那一轮被下一次 tick 的 `!active` 提前 resolve。改为模块级 `pollToken` 自增令牌 + `currentTimer` 句柄，tick 仅在令牌仍匹配时继续，天然互斥且卸载即失效。

- **`POST /voice/query` 异常捕获收窄且不再泄漏内部信息**：原先 `except (NotImplementedError, AttributeError)` 过宽——`query_voice` 内部真实 bug 抛出的 `AttributeError` 也会被误判为「供应商不支持」返回 501，误导排查。现改为：适配器缺失 `query_voice` 方法或显式抛 `NotImplementedError` 才视为不支持（返回 501）；方法体内部抛出的 `AttributeError` 等真实异常落到通用分支（记录日志、返回通用文案），不再被误判为不支持。通用 `except Exception` 不再把原始异常字符串回传前端（可能泄漏 `workspace_id` 等内部信息）。

- **创建音色优先采用百炼真实 `output.status`**：`_create_voice_by_clone` / `_create_voice_by_design` 原先把 `status` 写死为 `DEPLOYING`；若百炼 `create` 响应已带终态（如秒回 `OK`），前端仍会多空等一轮 3s。现改为读取 `data.output.status`，缺省才退化为 `DEPLOYING`，保持「创建即轮询」契约不变。

- **清理死导入**：删除 `providers/_bailian_speech_synthesizer.py` 中因移除 `_wait_voice_ready` 而失效的 `import asyncio` 与 `import time`（ruff F401）。

- **同步版本徽标**：`README.md` 与 `docs/en/README.md` 的版本徽标由 `v0.3.12` / `v0.3.10` 统一更新为 `v0.3.13`，与 `metadata.yaml` / `CHANGELOG` 三处一致。

## [0.3.12] - 2026-10-21

### Fixed

- **百炼复刻 / 设计适配文档变更并修复部署就绪竞态**：复刻与声音设计两种创建方式均改用 `audio` 字段携带参考音频（脱离已废弃的 `url`），`safe_payload` 脱敏键同步更名。创建后新增 `query_voice` 轮询（`_wait_voice_ready`，间隔 3s、上限 120s），等待 `DEPLOYING → OK` 才返回 `voice_id`，避免紧接着的合成因音色未就绪而失败；`UNDEPLOYED` 或超时直接抛出明确错误。轮询对网络抖动容错：单次 `query_voice` 的网关 5xx / 连接中断 / 超时仅记录并在下一轮重试，不会因偶发网络错误作废整轮等待；耗时改用 `time.monotonic()` 真实计时，不再累加常量。`_create_voice_by_design` 此前缺少轮询（设计路径创建完立即返回），现已补齐。新增 `TestVoiceDeploymentPolling` 与声音设计路径轮询测试，覆盖 OK / 失败终态 / 超时 / 网络抖动重试四态，并修正既有断言 `"url"` → `"audio"`。

## [0.3.11] - 2026-10-18

### Changed

- **背景图接口支持条件请求（ETag 304）**：`GET /astrbot_plugin_tts_enhancer/page-background` 现按**图片字节与显示参数（opacity / blur）共同**计算 ETag（SHA-256 前 16 位 hex、引号包裹的强验证器），并附加 `Cache-Control: private, no-cache`。浏览器再次进入管理页时自动携带 `If-None-Match`，响应表示未变则服务端返回 304（无 body），已下载的 base64 Data URL 由浏览器 HTTP 缓存透明交给 XHR——大背景图不再每次进入页面全量重传，而 iframe 沙箱禁用 Web Storage/Cache API 的老问题不动一行前端代码即被绕开。更换背景图或调整透明度/模糊度后 ETag 随之变化，不会把旧参数通过 304 继续发给前端。未配置背景图或文件读取失败时不附加缓存头（空响应体积极小，无缓存意义）。纯函数 `_build_page_background_response` 同步改为返回 `(响应 dict, ETag 或 None)` 二元组。

## [0.3.10] - 2026-10-17

### Added

- **通知 toast 出入场动画**：全部 4 处 toast（音色预览 / 百炼合成器 / 百炼 MiniMax / MiniMax 的复制、删除、上传等操作反馈）统一由 Vue `<Transition name="toast">` 驱动——0.2s 淡入并自下方 16px 升起，退场反向 0.15s，与 0.3.9 的模态框动画同一套节奏。toast 常态 `transform: translateX(-50%)` 承担水平居中，动画端点以 `translateX(-50%) translateY(16px)` 组合形式书写，避免覆盖居中变换；`prefers-reduced-motion: reduce` 下自动禁用。

## [0.3.9] - 2026-10-16

### Added

- **管理页进场动画**：页面内容与标签页切换淡入（`content-fade-in` / `tab-fade-in`，位移 8px），加载与切换更连贯；`prefers-reduced-motion: reduce` 下自动禁用。
- **模态框出入场动画**：全部 6 处模态（删除确认 / 音色预览 / 内联设计预览 / 复刻结果 ×2 / 设计结果）统一由 Vue `<Transition name="modal">` 驱动——遮罩 0.2s 淡入，模态盒 `translateY(8px) scale(0.97)` 轻弹入，退场反向 0.15s。选用 `<Transition>` 而非 CSS `animation`：动画类播完即被移除，元素回归无变换常态，不会在 DOM 上留下合成层或单位矩阵变换。

### Changed

- **全局音量条改为固定顶栏**：由页面流内 sticky 元素改为 `<Teleport to="body">` 的 fixed 顶栏（z-index 高于模态遮罩）——试听 / 预览时无需退出模态框即可调节音量；`.page-content` 以 padding 补偿其不再占据流内空间。
- **标签高亮条改用 transform 动画**：指示条从 `left/width` 逐帧布局改为 `transform: translateX + scaleX` 合成器动画并加 `will-change: transform`，背景图淡入期间切换标签不再掉帧。
- **模态遮罩与通知 toast 全部 Teleport 到 body**（6 遮罩 + 4 toast），固定层尺寸由 `100%` 改为 `100vw/100vh`（经典滚动条不再留未遮盖竖条）。该架构同时免疫页面级动画对 fixed 后代的包含块 / 层叠副作用，新增浮层时应遵循。

### Fixed

- **修复标签切换瞬时抛错**：`switchTab` 残留的 `nextTick` 调用（对应 import 已在先前重构中移除）会在切换标签时抛 `ReferenceError`，改为 `requestAnimationFrame`（rAF 回调必晚于当帧 DOM 挂载）。
- **修复模态框「只模糊表单 + 硬边界」**：根因为页面级淡入动画 `animation-fill-mode: both` 结束后 Chrome 保留合成器变换（computed transform 为单位矩阵而非 `none`），使固定遮罩被锚定到动画祖先的盒子而非视口；Teleport 到 body 后恢复全屏覆盖与水平居中。
- **修复音量条被模态遮罩压住**：根因为 `.page-content` 淡入动画留下的合成层即层叠上下文，将音量条的 z-index 锁死在 `#app` 子树内，body 级遮罩因此压过整个子树；随 Teleport 架构根治，模态打开态命中链恢复 `[滑块, 音量条, 遮罩]`。
- **修复子标签激活加粗宽度跳变**：8 个未带 `data-label` 的子标签（百炼系复刻 / 设计模式、MiniMax 与百炼 MiniMax 的上传 / URL / 列表页签）补上幽灵文本，预撑激活态加粗宽度——`.tab::after` 是全局规则，此前这些子标签切换时宽度会跳（已发布版本同样存在此现象）。
- 前三项均为 0.3.9 开发期由同批页面动画引入并同期修复，**未随 0.3.8 及更早版本流出**，已发布版本行为不受影响；子标签宽度问题为既有缺陷，本版顺手修复。

## [0.3.8] - 2026-10-06

### Added

- **管理页可配置背景图**：新增 `page_background`（file 类型）配置项，可上传单张背景图；配套 `page_background_opacity`（float，默认 0.5）与 `page_background_blur`（int，默认 0）两个显示参数。背景仅在有图时显示，为空则沿用主题背景。
  - 后端 `GET /<plugin>/page-background` 路由将上传图片读取为 base64 Data URL 返回，避免二进制穿桥与跨域/外链，保持离线可用；锁定在 `plugin_data` 目录内（防路径穿越），不做硬编码体积上限（由配置 hint 提示图片不宜过大）。
  - 前端 `applyPageBackground()` 仅在 `data_url` 非空时渲染 `#page-bg` 固定背景层；内容卡片与表单字段改为半透明磨砂，配置背景图后硬刷新即可看到背景透出。

## [0.3.7] - 2026-10-05

### Changed

- **测试 xfail 清理**：原 8 个 `@pytest.mark.xfail(strict=True)` 观察项实跑确认仍全部 xfail（无 XPASS），按性质拆分处置：
  - 设计取舍类（缺陷 #1 / #3 / #5，共 5 条用例）转为断言「已接受实际行为」的普通绿测（`tests/test_tts_parser.py`、`tests/test_main_helpers.py`、`tests/test_config.py`），类改名 `TestKnownDefects` → `TestAcceptedBehavior`，移除 `xfail` 装饰器与不再需要的 `import pytest`。
  - 上游担保 / 不可达类（缺陷 #6 / #14 / #15，共 3 条用例）**保留为绿测守卫**（仍锁定当前行为并保留回归哨兵，未删除）：三条用例均成功构造真实入参、测的是本仓库代码，删除反而丢失对未来行为变更的感知。其中 #14 因「不可达」论证在 `sub_agent` 重构后可能失效，额外在 `src/tts_service.py` 将 `log_enhanced_params` 分支的 `json.dumps` 纳入 `try/except`，消除中断风险；#6 / #15 则不修代码，仅守护当前行为。决策与依据记入新建 `docs/zh/KNOWN_LIMITATIONS.md`。
- 文档：`docs/zh/DEVELOPMENT.md` 8.3 明确「复核后不应长期保留 xfail」的处置约定（设计取舍转绿测、上游担保/不可达保留为绿测守卫而非删除）；`TEST_REPORT.md` 结论速览与质量门禁数字更新为当前状态（386 passed / 0 xfailed），并标注观察项已在 0.3.7 按性质处置。
- 版本号与 README / `docs/en/README.md` 版本徽章统一至 `v0.3.7`。

## [0.3.6] - 2026-10-05

### Changed

- **SubAgent 校验重试机制重构**：改为通过 `provider.text_chat(tool_calls_result=...)` 传结构化工具结果（真正的 `role:"tool"` 对象级循环：`[assistant(tool_calls), tool(tool_call_id, content)]`），替代此前拍平进 prompt 的半吊子方案——旧方案缺前置 `assistant(tool_calls)` 消息，严格 provider 会拒收。
  - 校验失败与工具执行异常统一以 `role:"tool"` 结构化回灌，供 LLM 修正后重试；仅当模型未发起工具调用时才以 `role:"user"` 提示其重新调用工具，以区分「工具结果」与「用户侧指令」两种语义。
  - 抽象 `build_enhance_tool` 进基类 `TTSProviderAdapter`：统一 `FunctionTool` 构造与 handler 接线，固定工具名为 `tts_enhance`；各适配器 `get_tool_schema` 只需声明自己的参数 schema（`minimax_speech_2_8` / `mimo_v2_5_tts` / `_bailian_speech_synthesizer` / `bailian_minimax_speech_2_8` 均已迁移）。
- 测试：新增 / 修正 SubAgent 重试用例，覆盖结构化回灌与 `build_enhance_tool` 抽象，并保留上游担保 / 设计取舍类的 xfail 观察项。
- 文档与徽章：`docs/zh/ARCHITECTURE.md` 与 `docs/zh/DEVELOPMENT.md` 将「回填上下文重试」旧拍平描述改为「以 `role:"tool"` 结构化工具结果（`tool_calls_result`）回灌重试」，并补充 `build_enhance_tool` 抽象说明；README 与 `docs/en/README.md` 版本徽章统一至 `v0.3.6`。

## [0.3.5] - 2026-10-04

### Added

- **文档体系补齐**（此前仅有 README）：
  - 新增架构文档 `docs/zh/ARCHITECTURE.md`：设计目标与定位、四层整体架构（含 mermaid 流程图）、请求生命周期（标签触发 + 工具触发两条路径）、核心模块分解（`main.py` / `src/*` / `providers/*` / `pages/tts_manager`）、适配器体系（抽象基类接口契约 / `ProviderFactory` 自动发现 / 百炼公共基类 / 能力说明书机制）、多供应商回退与人格路由、SubAgent 增强机制、前端架构、配置系统、安全设计（file_id 白名单 + 路径穿越二次防护 + entry_id 校验 + 上传扩展名白名单 + api_key 脱敏）、数据目录与持久化
  - 新增开发指南 `docs/zh/DEVELOPMENT.md`：环境准备（AstrBot 运行 / pytest 测试 / 前端免构建）、目录结构、新增供应商 5 步清单、适配器开发详解、`call_api` 的 `voice_id` 覆盖约定、utils 复用、参数校验与清洗、能力说明书编写规范、`_conf_schema.json` 扩展、前端接入（componentMap / providerConfig / bridge / composables）、测试规范（含 xfail 固化缺陷约定）、代码风格、发布流程、常见陷阱
  - 新增英文 README `docs/en/README.md`（结构对齐中文版，并链接中文架构 / 开发文档）
  - `README.md`「文档与更新」一节补充指向架构文档、开发指南、英文 README 的导航链接
  - 中英文 README 页首互链语言切换（`[English](docs/en/README.md) · 简体中文` 与 `[中文](../../README.md) · English`）
  - 同步修正文档与 0.3.4 的不一致：移除已删除的 `src/file_server.py` 相关描述（Web 路由端点、临时文件服务器章节、安全设计条目）、音色复刻改为管理页浏览器内 Data URL 提交、版本徽章更新；新增 LICENSE（AGPL-3.0）

## [0.3.4] - 2026-10-02

### Changed

- **百炼 Qwen Audio / CosyVoice 音色复刻切换为 Data URL**：管理页在浏览器内将 wav/mp3/m4a（≤ 10MB）编码为规范 MIME 的 Base64 Data URL，并直接提交至音色创建接口；移除公网音频 URL 入口、外部访问地址、内部监听端口与公网 IPv4/防火墙提示。
- **复刻入参收紧**：后端仅接受 `audio_data_url`，校验 Data URL 格式、`audio/wav` / `audio/mpeg` / `audio/mp4` MIME、Base64 完整性及 10MB 上限；Debug 日志仅记录 MIME 与解码后字节数，不再输出音频正文。
- **管理页文案对齐官方命名**：选项卡改为「声音复刻」（与「声音设计」对应），移除 Data URL 等实现细节提示。

### Removed

- 删除 `src/file_server.py`、`/start_file_server`、`/stop_file_server` 及仅为临时公网文件服务引入的 `aiohttp` 测试依赖；通用 `/upload` 与供应商 `/file/*` 路由保留，继续服务其他供应商文件流程。
- **Breaking**：百炼 Qwen Audio / CosyVoice 的 `/voice/create` 复刻入参由 `audio_url` 改为 `audio_data_url`，不再兼容公网 URL。

## [0.3.3] - 2026-09-29

### Added

- **pytest 测试套件**（`pytest.ini`、`tests/`、`requirements-tests.txt`）：以 `asyncio_mode = auto` 覆盖非 happy path 场景，共 329 用例通过、8 条 xfail 观察项、0 条 xpass（共移除 10 条「写死缺陷现状」的非 xfail 测试，避免挡住后续修复：含 8 条 `_current_behavior` 与 2 条锁死嵌套标签 / bool 窗口现状的用例；P1-4 修复后将原 xfail 转为普通回归用例；xfail 观察项均属上游担保 / 设计取舍 / 不可达，非本仓库责任）
  - `tests/conftest.py`：向上探测 AstrBot 源码根目录（不再硬编码 `parents[2]`）并用 `pytest.importorskip("astrbot.core.provider")`，脱离 AstrBot 源码时优雅跳过而非崩溃；新增 `requirements-tests.txt` 显式声明 `pytest` 与 `pytest-asyncio`
  - `main.py`：文件 ID 校验与路由、entry_id 类型与越界校验
  - `providers/`：MiniMax 与百炼适配器的参数校验、音色生命周期（克隆 / 设计 / 列表 / 删除）、voice_id 生成熵、mode 大小写
  - `src/`：`tts_service` 降级与参数处理、`tts_parser` 入参校验、配置加载
  - 基类 `TTSProviderAdapter` 的 `validate_voice_id` / `_count_text_chars` / `_as_float` / `_as_int` 等通用工具

### Fixed

- **修复补充测试过程中发现的若干真实缺陷**
  - `main.py`：文件 ID 校验放宽点号并新增 `_parse_entry_id()` 统一校验类型与越界（排除 bool）；8 处裸比较全部收敛（P0-1、P1-3）
  - `src/tts_service.py`：无文档降级分支补 `continue`；空文本校验改用 `api_params.get("text")`；`conv_mgr` 与 `persona_manager` 判空（P1-1、P2-5、P3-4）
  - `src/tts_parser.py`：非字符串入参直接返回空列表（P3-6）
  - `providers/base.py`：字符计数改用 `unicodedata.east_asian_width`（CJK / 全角 / emoji 按 2 计）；原 `_as_number` 拆分为 `_as_float()` / `_as_int()` 两个类型安全助手（兼容 LLM 以字符串返回的数字、排除 bool）（P1-5、P2-2、P3-3a）
  - `providers/minimax_speech_2_8.py`：voice_id 自动生成改用 uuid 熵替代 `id(self)`；`mode` 大小写归一（P2-1、P3-2）；`sanitize_params` 对 `speed`/`vol`/`pitch` 用 `_as_float` 归一到数值，避免 LLM 以字符串返回的数字经 `voice_setting` 原样传给 API（P1-5 收尾，与百炼对齐）
  - `providers/__init__.py`：`get_adapter` 非 dict 入参判空返回 None（P3-5）
  - **百炼适配器一致性收敛**：`validate_params` / `sanitize_params` 改用基类 `_as_int` / `_as_float`，修复原先以 `isinstance(x, (int, float))` 守卫导致「拒字符串数字」且「漏掉 bool」的问题，与 MiniMax 行为对齐
  - `src/config.py`：供应商排序新增 `priority` 兜底——非数值（手工编辑 / 上游回归）归一到 100 并输出 Warning，避免 `sorted` 因 int/str 混排抛 `TypeError`（P1-4，原归上游担保，现加一行防御并显式告警，不静默吞掉回归）

## [0.3.2] - 2026-09-28

### Added

- 支持按人格绑定 TTS 供应商音色
  - `_conf_schema.json` 所有供应商模板新增 `persona_id` 配置项（`select_persona` 选择器），用于将供应商绑定到指定人格；留空则作为通用兜底音色
  - `TTSService.get_current_persona()` 返回类型改为 `(prompt, persona_id)` 元组，供人格提示词与音色绑定共同复用
  - `TTSService.synthesize()` 按当前人格将供应商分区为「人格专属音色」与「通用兜底音色」：优先尝试专属音色，全部失败且存在通用音色时报 Warning 并回退；无专属配置时静默使用通用音色；无任何可用音色或专属音色失败且无通用兜底时输出 Warning 提示
- 供应商配置初始化时检测 `display_name` 重名与 `priority` 重复
  - 重名条目自动追加数字后缀（`#2`、`#3`…），重复优先级保持配置顺序依次尝试，两者均输出 Warning 提示

## [0.3.1] - 2026-09-25

### Added

- CosyVoice V3.5 增加 LaTex 支持

## [0.3.0] - 2026-09-24

### Added

- 新增小米 MiMo V2.5 TTS 供应商（`mimo_v2_5_tts`），通过 OpenAI 兼容的 `chat/completions` 端点调用
  - 新增后端适配器 `MimoV2_5TTSAdapter`，支持三种模型：预置音色（`mimo-v2.5-tts`）、文本设计音色（`mimo-v2.5-tts-voicedesign`）、音频复刻（`mimo-v2.5-tts-voiceclone`）
  - MiMo 音频复刻样本使用 `file` 类型配置项（复用 AstrBot 内置文件上传组件），上传后以相对路径 `files/...` 持久化
  - 能力说明书拆分为通用（`mimo_v2_5_tts.md`）与预置音色专用（`mimo_v2_5_tts_preset.md`）两份，预置音色文档额外包含唱歌标签（`(唱歌)`/`sing`/`singing`）说明，并仅对预置音色模型加载
  - 音频复刻样本在适配器初始化时预编码并落盘缓存至 `<plugin_data>/cache/mimo_voiceclone/`，缓存键含文件 mtime/size 实现变更自动失效，Base64 编码后超 10MB 的样本提前抛错
  - 端点硬编码为官方地址，输出格式支持 `wav`/`mp3`/`pcm`（`pcm` 即 `pcm16`）
  - `_conf_schema.json` 新增 `mimo_v2_5_tts` 模板，通过 `model` 下拉 + `condition` 按所选模型分派音色 / 设计描述 / 复刻样本字段

### Changed

- 所有供应商模板的 `api_key` 配置项新增 `"secret": true`，管理面板以密码框遮罩显示
- 主流程将 `_data_dir` 的注入提前到供应商适配器实例化之前（`src/tts_service.py`、`main.py`），使适配器在 `__init__` 中即可读取数据目录完成样本预编码，路径来源与其他供应商保持一致（均从配置注入，无硬编码）

## [0.2.9] - 2026-09-22

### Added
- 新增百炼 MiniMax Speech 2.8 供应商（`bailian_minimax_speech_2_8`），通过阿里云百炼平台调用 MiniMax Speech 2.8 模型
  - 新增后端适配器 `BailianMinimaxSpeech2_8Adapter`，支持 HD/Turbo 两种模型，实现语音合成、声音复刻、音色列表查询与删除
  - 声音复刻支持本地音频文件（自动转 Base64 Data URL）与公网 URL 两种方式
  - 支持可选示例音频（`clone_prompt`）、语言增强、降噪、音量归一化、AIGC 水印等复刻参数
  - 新增前端配置组件 `bailian_minimax_speech_2_8.js`，提供「上传音频文件 / 使用音频 URL / 音色列表」三个标签页
  - `_conf_schema.json` 新增 `bailian_minimax_speech_2_8` 模板，`app.js` 注册组件映射与显示名称
- 复刻成功后展示试听窗口，支持播放 `demo_audio` 试听音频
- 未激活音色管理：复刻音色通过 KV（`bailian_minimax_unactivated_list`）本地存储未激活列表，音色列表分区展示未激活/复刻/系统音色，支持「预览激活」与「删除」操作

### Changed
- **文档共享机制**：`TTSProviderAdapter` 新增 `DOCS_KEY` 类属性，供应商可显式指定复用的能力文档文件名，避免相同模型说明文档的重复拷贝
  - 百炼 MiniMax 通过 `DOCS_KEY = "minimax_speech_2_8"` 复用官方 MiniMax 2.8 文档，删除冗余副本 `bailian_minimax_speech_2_8.md`
- **音频解码播放逻辑抽取**：`useAudioManager` 新增 `base64ToBlobUrl(data, mime)` 与 `hexToBlobUrl(data, mime)` 两个纯函数，统一消除四处重复的「字节解码 → Blob → objectURL」链路
  - `voice_preview_modal.js`、`bailian_speech_synthesizer.js`、`minimax_speech_2_8.js` 均改用上述工具，删除 `minimax_speech_2_8.js` 内联的 `hexToUint8Array`
- 百炼 MiniMax 后端 voice_id 支持自动生成（未提供时生成 `Clone_时间戳` 格式）、完整格式校验（长度 8-256、首字母、字符集、末位字符）
- 百炼 MiniMax 后端补充 `latex_read` 校验、`voice_generation` 类型解析、`base_resp` 空值兜底
- 前端 `LANGUAGE_BOOST` 校验与 voice_id、试听文本校验对齐官方 MiniMax 逻辑
- 后端日志对 Data URL 做截断，避免 Base64 音频数据撑爆 Debug 日志

## [0.2.8] - 2026-09-21

### Added
- 新增百炼 Qwen Audio 3.1 TTS 支持（`bailian_qwen_audio_3_1_tts`）
  - 新增后端适配器 `BailianQwenAudio3_1TTSAdapter`，复用现有 `BailianSpeechSynthesizerAdapter`
  - 新增声音复刻/声音设计能力文档 `bailian_qwen_audio_3_1_tts.md` 与 `bailian_qwen_audio_3_1_tts_design.md`
  - 新增前端配置组件 `bailian_qwen_audio_3_1_tts.js`
  - `_conf_schema.json` 新增 `bailian_qwen_audio_3_1_tts` 模板
  - `app.js` 注册新供应商组件映射与显示名称
- 公共前端组件 `bailian_speech_synthesizer.js` 支持 `availableModels` 配置，模型版本下拉动态渲染

### Changed
- Qwen Audio 3.1 仅提供 `flash` 模型版本，前端下拉不再展示 `plus`，避免误选导致 API 报错
- `currentEntry` 监听逻辑增加模型版本回退：当配置中的 model 不在当前供应商支持列表时，自动回退到第一个可用版本

## [0.2.7] - 2026-09-20

### Changed

- 前端重复复制逻辑抽提为 `pages/tts_manager/composables/useClipboard.js`，通知框抽提为 `pages/tts_manager/composables/useToast.js`

- **统一音频播放管理**：所有供应商组件（百炼、MiniMax）接入 `useAudioManager` 单例，实现跨组件共享播放状态与音量控制
  - 页面顶部新增 sticky 全局音量条，移除各组件内的独立音量条
  - 各播放按钮支持 toggle：正在播放时显示为「⏹ 停止」，点击可停止
  - 播放新音频时自动停止上一个音频，避免多音频同时播放
  - 列表预览同一音色正在播放时直接停止，不重复请求后端

- **`call_api` 新增 `voice_id` 显式参数**（`providers/base.py`、百炼、MiniMax 适配器）：
  - 抽象方法签名新增 `voice_id: Optional[str] = None`，用于在合成时显式覆盖配置中的音色 ID（典型场景：音色预览）
  - 百炼适配器：`voice = voice_id or config.get("voice")`，移除原先 `raw_params.get("voice")` 兼容分支
  - MiniMax 适配器：`voice_id = voice_id or config.get("voice_id")`，同上
  - 各供应商配置键名保持与上游 API 命名一致（百炼 `voice`、MiniMax `voice_id`），不强制统一

- **音色预览路由重构**（`main.py`）：
  - `/voice/preview` 改为通过 `call_api(..., voice_id=voice_id)` 显式传参
  - `raw_params` 语义收敛为「SubAgent 工具产出的增强参数」，调用方控制信号（如预览覆盖音色）不再注入其中

- **百炼配置冲突检查前移到 `__init__`**：
  - 原先在 `call_api` 中每次合成时检测 `config.model` 与 `voice` 解析出的 model 是否冲突，
    现改为初始化时检查一次并输出警告
  - 移除 `raw_params["_suppress_model_warning"]` 私有控制键，`raw_params` 不再混入调用方控制信号
  - `call_api` 签名保持与 base 一致，不引入百炼独有的参数

- **前端公共组件目录重组**：`pages/tts_manager/components/` 下新增 `common/` 子目录，集中收纳跨供应商共享的公共组件
  - `bailian_speech_synthesizer.js` 从 `components/` 移入 `components/common/`
  - 各供应商组件的导入路径同步调整为 `./common/xxx.js`（涉及 `bailian_qwen_audio_3_0_tts.js`、`bailian_cosyvoice_v3_5.js`、`minimax_speech_2_8.js`）
  - 百炼通用组件内部对 composables 的引用调整为 `../../composables/xxx.js`

- **抽取音色预览模态框为公共组件** (`pages/tts_manager/components/common/voice_preview_modal.js`)：
  - 封装「输入预览文本 → 调用 `voice/preview` → 播放 / 停止」的完整交互流程，内部使用 `useToast` / `useAudioManager`，与其它组件共享全局音频单例
  - props 支持 `visible`（v-model）/ `bridge` / `entryId` / `voiceId` / `initialText` / `idPrefix` / `defaultFormat` / `title`
  - `idPrefix` 用于隔离不同调用方的播放标识（避免「列表预览」与「设计预览」等按钮状态互相干扰）
  - 同一音色正在播放时点击「试听」→ 直接切换为停止，不重复请求后端（toggle 语义）
  - 通过 `previewed` 事件把预览结果通知父组件，便于激活未激活音色后刷新列表
  - 内置 `defaultFormat` 兜底：后端未返回 `format` 时按调用方指定格式构造 Blob
  - `bailian_speech_synthesizer.js` 与 `minimax_speech_2_8.js` 均改用该组件
    - 百炼（列表预览）：`id-prefix="list_preview"`、`default-format="mpeg"`
    - MiniMax：`id-prefix="preview"`，并监听 `@previewed="onVoicePreviewed"` 实现「未激活音色被激活后自动从本地列表移除」

- **抽取删除确认模态框为公共组件** (`pages/tts_manager/components/common/delete_confirm_modal.js`)：
  - 受控组件，通过 `v-model:visible` 控制显隐；props 支持 `title` / `message` / `confirmText` / `cancelText` / `maxWidth`
  - 点击遮罩或「取消」按钮 → `emit('cancel')` 并自动关闭；点击「确认」按钮 → `emit('confirm')`，**不自动关闭**（便于父组件在异步删除失败时保留弹窗让用户重试）
  - 提供默认插槽以承载自定义消息内容（如内嵌加粗的 `voice_id`）
  - `bailian_speech_synthesizer.js` 与 `minimax_speech_2_8.js` 均改用该组件，移除各自内联的删除确认模态框实现
    - 百炼：使用默认插槽渲染「确定要删除音色 **{voice_id}** 吗？」
    - MiniMax：通过 `message` prop 传入动态消息，删除逻辑保留在 `deleteModal.onConfirm` 回调中
  - 调用方业务逻辑保持不变（`deleteModalVisible` / `deleteTargetId` / `deleteModal` 等状态与 `deleteVoice` / `confirmDelete` / `cancelDelete` 方法签名保持原样）
  - `style.css` 新增 `.delete-confirm-body` 与 `.delete-confirm-actions` 类，保持原有视觉样式

- **抽取文本字数校验为公共 composable** (`pages/tts_manager/composables/useTextValidator.js`)：
  - 新增 `countChars(text)`（汉字按 2 字符、其余按 1 字符）与 `validateText(text, options)` 两个导出
  - `validateText` 支持 `label` / `min` / `max` / `required` 参数，返回 `{ valid, error, count }`，便于同时驱动「红框 / 提示文案 / 字符计数 / 提交按钮禁用」四项 UI 状态
  - **统一报错文案**：
    - 必填未填 → `{label}不能为空`
    - 低于下限 → `{label}不能少于 {min} 字符（当前 {count} 字符）`
    - 超出上限 → `{label}不能超过 {max} 字符（当前 {count} 字符）`
  - 仅保留 Voice ID / 音色前缀等厂商规则差异较大的校验在各供应商组件内本地实现，其余文本长度校验全部接入 `useTextValidator`
  - `bailian_speech_synthesizer.js`：`voice_prompt`（≤ 500）、`preview_text`（15 ~ 200）改为基于 `validateText` 的 `voicePromptValidation` / `previewTextValidation` computed，并向下暴露 `voicePromptError` / `previewTextError` 供模板渲染
  - `minimax_speech_2_8.js`：`cloneParams.text`（≤ 1000）、`cloneParams.text_validation`（≤ 200）、`designForm.preview_text`（≤ 500）、`designForm.prompt`（新增必填校验）改为基于 `validateText` 的 computed
  - 后端 `providers/base.py` 已有的 `_count_text_chars` / `validate_text_length` 保持不变，前后端计数规则（汉字 = 2 字符）继续对齐

- **MiniMax 声音设计 hint 补充字数上限说明**：
  - 「预览文本」的 hint 由原来的「试听音频的合成将收取 2 元/万字符的费用」调整为「最大 500 字符（汉字按 2 字符计算）；试听音频的合成将收取 2 元/万字符的费用」

### Fixed

- **修复百炼声音设计「预览文本」为空时不报错的 bug** (`pages/tts_manager/components/common/bailian_speech_synthesizer.js`)：
  - 原模板对 `preview_text` 的 `:class="{'input-error': ...}"` 与 `v-if="..."` 均带有 `&& designForm.preview_text` 条件，导致用户清空输入框后既无红框也无错误提示，仅「设计音色」按钮被禁用，无法得知原因
  - 现统一改为直接基于 `!isPreviewTextValid` / `previewTextError` 渲染，空值时正确显示红框与「⚠️ 预览文本不能为空」
  - 「声音描述」字段同步做相同处理，`voice_prompt` 为空时也会立刻给出红框与提示

- **修复 MiniMax 声音设计「音色描述」为空时无任何提示的问题** (`pages/tts_manager/components/minimax_speech_2_8.js`)：
  - 新增 `designPromptError` computed（基于 `validateText(designForm.prompt, { label: '音色描述', required: true })`），并在模板中以 `:class` / `error-hint` 形式接入，为空时显示红框与「⚠️ 音色描述不能为空」
  - `isDesignEnabled` 改为直接基于 `!designPromptError && !designTextError && isDesignVoiceIdValid`，去掉原先单独判断 `designForm.prompt.trim().length > 0` 的分支，避免校验分散
  - `performDesign()` 的前置校验改为直接复用 `designPromptError.value` / `designTextError.value`，与模板展示的文案保持一致

- **统一 logger 获取方式** (`src/file_server.py`、`providers/utils/audio.py`、`main.py`、`src/config.py`、`src/sub_agent.py`、`src/tts_service.py`、`providers/*`)：
  - 移除内置 `logging` 模块的 `import logging` / `logging.getLogger(__name__)` 用法（涉及 `src/file_server.py`、`providers/utils/audio.py`）
  - 全部 `from astrbot.core import logger` 统一改为 `from astrbot.api import logger`
  - 修复后全量检索无 `logging.getLogger` / `astrbot.core import logger` 残留

- **修复临时文件服务器的路径穿越风险** (`main.py`)：
  - `start_file_server` / `stop_file_server` / `file_upload` 原先将用户可控的 `file_id` 直接与 `self.plugin_data_path / 'uploads'` 拼接，含 `../` 的 `file_id` 可越权读取或 `unlink` uploads 之外的文件
  - 新增模块级 `_validate_file_id()`：以白名单正则 `^[A-Za-z0-9_\-]{1,128}$` 从字符集上排除 `.`、`/`、`\` 等一切路径分隔符
  - 新增 `TTSEnhancerPlugin._resolve_uploads_path()`：在 `Path.resolve()` 后再次比较父目录，作为防御性编程，确保解析结果不逃逸出 `uploads`
  - 三个路由在入口处校验，非法 `file_id` 返回 `400 非法 file_id: ...`，不再触达文件系统
  - `upload_file` 顺带对上传文件扩展名做白名单（wav / mp3 / m4a / aac / ogg / flac），避免异常后缀文件落入 `uploads` 目录

## [0.2.6] - 2026-09-18

### Changed

- 删除职责被拆分完全的 parse_subagent_response 函数
- 百炼现在会将 MODEL_NAME 拼接进 get_subagent_system_prompt
- **抽取供应商后端公共逻辑到 `providers/utils/`**：
  - 新增 `providers/utils/http.py`：
    - `bearer_headers()`：统一构造 Bearer 认证请求头，支持可选 `Content-Type: application/json`
    - `extract_error_message()`：统一从响应 JSON 提取错误信息（`message` → `error` → `detail` → 回退文本）
  - `providers/utils/audio.py` 新增 `save_audio_bytes()`：统一音频字节落盘逻辑（校验 `_data_dir`、创建目录、时间戳命名、写入文件）
  - 百炼适配器：5 处请求头构造、3 处错误信息提取、`_download_audio()` 落盘逻辑改为复用上述工具
  - MiniMax 适配器：9 处请求头构造、`call_api()` 落盘逻辑改为复用上述工具
  - MiniMax 适配器新增 `_check_base_resp()` 私有方法，收敛 8 处重复的 `base_resp.status_code` 状态检查，各调用点保留原有失败处理语义（抛异常 / 记录日志并返回）

## [0.2.5] - 2026-09-07

### Added

- **基类新增通用校验工具** (`providers/base.py`)：
  - `validate_voice_id()`：校验音色 ID 格式（长度 8 ~ 256，首字母英文字母，仅允许字母/数字/-/_，末位不可为 - 或 _）
  - `_count_text_chars()`：默认 CJK 统一汉字按 2 字符计数，其他字符按 1 字符，与前端 `countChars` 逻辑保持一致
  - `validate_text_length()`：基于 `_count_text_chars` 进行文本长度校验，支持 `min_len`/`max_len`/`field_name` 参数
  - 各适配器可直接调用基类方法，无需重复实现校验逻辑

- 增补 Doc strings

### Changed

- **MiniMax Speech 2.8 适配器** (`providers/minimax_speech_2_8.py`)：
  - `_create_voice_by_clone()` 中：
    - 调用 `validate_voice_id()` 校验自定义 `voice_id`（若提供），校验失败抛出 `ValueError`
    - 调用 `validate_text_length()` 校验 `text`（试听文本，≤ 1000 字符）和 `text_validation`（ASR 验证文本，≤ 200 字符）
    - 增加 `accuracy` 范围校验 (0 ~ 1)，超出范围时自动回退为默认值 0.7 并记录警告
  - `_create_voice_by_design()` 中调用 `validate_text_length()` 校验 `preview_text`（≤ 500 字符）
  - 移除原有的硬编码长度检查 (`len(preview_text) > 500`)，统一使用基类 `_count_text_chars` 计数规则

- **百炼 Speech Synthesizer 适配器** (`providers/_bailian_speech_synthesizer.py`)：
  - `_create_voice_by_clone()` 中增加 `max_prompt_audio_length` 范围校验 (3.0 ~ 30.0)，若不在范围内抛出 `ValueError`
  - `_create_voice_by_design()` 中调用 `validate_text_length()` 校验 `voice_prompt`（≤ 500 字符）和 `preview_text`（15 ~ 200 字符）
  - 确保设计模式下的文本校验规则与前端一致

- **前端组件** (`pages/tts_manager/components/*.js`)：
  - 无功能性变更，但后端校验规则已与前端对齐，消除字符计数不一致的潜在问题

### Fixed

- **修复前后端校验不一致问题**：
  - 原后端使用 Python `len()` 按 Unicode 码点计数 (中文 = 1)，前端使用汉字 = 2 字符计数，现统一为汉字 = 2 字符
  - MiniMax 试听文本（`text`）和 ASR 验证文本（`text_validation`）后端补全长度校验，防止超长文本导致 API 失败
  - 百炼 `voice_prompt` 和 `preview_text` 补全长度校验，与前端限制保持一致
  - `accuracy` 和 `max_prompt_audio_length` 补全数值范围校验，避免无效参数传递到 API

## [0.2.4] - 2026-09-06

### Added

- 添加 logo.png

### Changed

- 更新 README.md

## [0.2.3] - 2026-09-06

### Added

- **新增 MiniMax Speech 2.8 完整前端管理界面** (`pages/tts_manager/components/minimax_speech_2_8.js`)：
  - 支持复刻音频（主音频）与示例音频的文件管理：上传 (含自定义文件名)、列表展示、播放、删除
  - 支持音色复刻（克隆）与声音设计两种创建模式，完全遵循 MiniMax API 规范
  - 集成全局音频播放控制：统一管理播放实例，点击播放/停止切换，音量滑条实时调节
  - 前端表单校验 (汉字按 2 字符，其他按 1 字符)：
    - Voice ID：长度 8-256，首字母英文字母，仅允许字母/数字/-/_，末位不可为 - 或 _
    - 试听文本：≤ 1000 字符
    - ASR 验证文本：≤ 200 字符
    - 声音设计预览文本：≤ 500 字符
    - 上传按钮、复刻/设计按钮在条件不满足时自动禁用
  - 自定义删除确认模态框（替代 `confirm()`，适配 iframe 沙箱）
  - 音色列表分区展示：自定义音色（克隆/设计）和系统音色，系统音色显示名称与描述且不可删除
  - 未激活音色管理 (`minimax_unactivated_list` KV 存储)：
    - 复刻/设计成功后提供 “删除”（调用 API 删除服务端音色）与 “保留”（存入本地 KV）选项
    - 音色列表新增 “未激活音色” 分区，显示本地保留的未激活音色
    - 点击 “预览 (激活)” 调用语音合成接口激活音色，激活后自动从本地移除并刷新服务端列表
    - 仅在存在未激活音色时显示提示横幅
  - 重要通知横幅：补充临时音色说明、预览扣费提示、定价文档复制链接
  - 文件上传流程重构：先调用 `/upload` 上传到本地，再调用 `/file/upload` 透传给适配器，适配器处理校验与裁剪

- **前端组件注册** (`pages/tts_manager/app.js`)：
  - 将 `MinimaxSpeech2_8` 组件映射到 `minimax_speech_2_8` 模板键

- **通用路由增强** (`main.py`)：
  - `/file/upload` 改为纯透传：仅提取 `entry_id` 和 `file_id`，其余参数（含 `purpose`、`filename` 等）全部透传给适配器
  - `/upload` 简化为仅保存文件，不再包含校验逻辑，保持单一职责

### Changed

- **适配器文件上传增强** (`minimax_speech_2_8.py`)：
  - `upload_file()` 支持 `filename` 参数，允许用户自定义上传文件名（自动补全扩展名）
  - 文件大小限制由 15MB 恢复为 20MB（与 MiniMax 官方一致）

- **前端交互优化**：
  - 示例音频上传：文件选择、自定义文件名、源文本输入、上传按钮布局调整（源文本与上传按钮同排）
  - 音色列表列调整：自定义音色新增“描述”列，系统音色新增“名称”和“描述”列
  - 播放按钮动态样式：播放时变为红色 (`btn-danger`)，停止时恢复默认
  - 表格内操作按钮增加间距（CSS 全局规则 `td .btn-sm { margin-right: 6px; }`）
  - 试听模型版本与语言增强选项仅在试听文本非空时显示

- **未激活音色删除逻辑**：
  - 删除未激活音色时同步调用 MiniMax API 删除服务端音色 (`/voice/delete`)，确保两端一致

## [0.2.2] - 2026-09-05

### Added

- **新增 MiniMax Speech 2.8 适配器** (`providers/minimax_speech_2_8.py`)：
  - 支持 `speech-2.8-hd` 和 `speech-2.8-turbo` 模型
  - 支持情感标签 (`emotion`)、语速 (`speed`)、音量 (`vol`)、语调 (`pitch`)、语言增强（`language_boost`）
  - 支持 LaTeX 朗读 (`latex_read`)，自动强制 `language_boost=Chinese`
  - 支持文本内联语气词标签（`(laughs)`、`(sighs)` 等）和停顿控制（`<#x#>`）
  - 实现文件管理：`upload_file()`、`list_files()`、`get_file_content()`、`delete_file()`
  - 实现音色管理：`create_voice()` (克隆/设计)、`list_voice()`、`delete_voice()`

- **新增通用音频工具模块** (`src/audio_utils.py`)：
  - `get_audio_duration()`：基于 `pydub` 获取音频时长
  - `validate_audio_duration()`：校验音频时长是否在指定范围内
  - `trim_audio_to_max()`：超长音频自动裁剪（保留开头部分）
  - `AudioConstraints`：定义各供应商的时长约束常量

- **新增供应商文件管理路由** (`main.py`)：
  - `POST /file/upload`：上传文件到供应商，支持 `**kwargs` 透传
  - `POST /file/list`：列出供应商文件
  - `POST /file/get`：获取文件内容（Base64 音频）
  - `POST /file/delete`：删除供应商文件

- **新增通用 KV 存储路由** (`main.py`)：
  - `POST /kv/set`：存储键值对
  - `POST /kv/get`：获取键值对
  - `POST /kv/delete`：删除键值对

- **配置 Schema 新增 `minimax_speech_2_8` 模板** (`_conf_schema.json`)：
  - 认证配置：`api_key`、`voice_id`
  - 模型版本：`HD` / `Turbo`
  - 音频参数：`sample_rate`、`format`、`bitrate`、`channel`
  - 文本规范化：`text_normalization`（默认开启）

- **新增 MiniMax 能力文档** (`docs/minimax_speech_2_8.md`)：
  - 支持的参数与枚举值说明
  - 文本内联控制（语气词标签、停顿标记）
  - 功能示例与完整调用示例
  - SubAgent 参数生成指引

### Changed

- **通用上传路由升级** (`main.py /upload`)：
  - 新增可选的时长校验参数：`min_sec`、`max_sec`、`auto_trim`
  - 超长音频支持自动裁剪 (`auto_trim=true`)，保留 `max_sec - 0.5s` 的前段

- **适配器文件管理方法统一为 `**kwargs` 风格** (`minimax_speech_2_8.py`)：
  - 移除硬编码 `purpose` 参数，统一使用 `**kwargs` 接收扩展参数
  - 提升可扩展性，支持未来新增文件用途

- **路由参数透传优化** (`main.py`)：
  - 文件管理路由使用 `{k: v for k, v in data.items() if k not in ['file', 'entry_id']}` 透传所有未知参数
  - 适配器调用处添加 `# type: ignore` 注释，消除 Pylance 静态检查警告

## [0.2.1] - 2026-09-04

### Added

- **新增百炼 Speech Synthesizer 通用前端组件** (`pages/tts_manager/components/bailian_speech_synthesizer.js`，1070 行)：
  - 统一支持上传 (upload)、公网 URL (url)、声音设计（design）三种音色创建模式
  - 通过 `providerConfig` prop 适配不同供应商：`displayName` / `supportedLanguages` / `supportsSystemVoices` / `systemVoiceLinks` / `designHelpLink`
  - 内置 Toast 反馈机制（success/error，3 秒自动消失）
  - 内置独立预览模态框 (与设计模式预览分离)，支持自定义文本试听、保留或删除
  - 完整表单校验：upload 模式字段非空、URL 合法、design 模式字符数（汉字按 2 字符计，voice_prompt ≤ 500、preview_text 15 ~ 200）
  - 内置删除确认模态框，避免沙盒环境 `confirm()` 被拦截
- **新增 CosyVoice v3.5 前端组件** (`pages/tts_manager/components/bailian_cosyvoice_v3_5.js`)：作为通用组件的薄封装，声明 `displayName`、12 种支持语言、`supportsSystemVoices: false` (v3.5 不支持系统音色)、设计音色帮助链接
- **前端 app.js 接入 CosyVoice v3.5 选项卡**：组件映射表与显示名映射表新增 `bailian_cosyvoice_v3_5` 条目

### Changed

- **前端重构**：`bailian_qwen_audio_3_0_tts.js` 从 1030 行的内联实现改为 33 行的 `BailianSpeechSynthesizer` 包装层，仅声明 Qwen 特有的 `providerConfig`（16 种支持语言、系统音色列表、帮助链接）
- **Provider 工厂鲁棒性增强** (`providers/__init__.py`)：新增 `obj.__module__ == module.__name__` 检查，防止基类通过多继承方式被重复发现并注册到错误模块名下
- **适配器日志安全增强** (`providers/_bailian_speech_synthesizer.py`)：初始化时对 `entry` 字典做 `api_key` 脱敏 (仅保留后 5 位，前缀 `*****`)，避免 API Key 写入 debug 日志

## [0.2.0] - 2026-08-31

### Added

- **新增百炼 CosyVoice v3.5 适配器** (`bailian_cosyvoice_v3_5.py`)：
  - 支持 `cosyvoice-v3.5-flash` 和 `cosyvoice-v3.5-plus` 模型
  - 支持语言列表 (12 种)：zh、en、fr、de、ja、ko、ru、pt、th、id、vi
  - 适配器仅需设置 `MODEL_NAME = "cosyvoice-v3.5"` 和 `VALID_LANGS`，即可复用基类所有能力
  - **注意**：CosyVoice v3.5 不支持系统音色，仅支持声音复刻与声音设计生成的定制音色

- **新增百炼 Speech Synthesizer 公共基类** (`_bailian_speech_synthesizer.py`，以下划线前缀防止自动发现注册)：
  - 抽取 Qwen-Audio-TTS 与 CosyVoice 的公共逻辑，消除重复代码
  - 通过 `MODEL_NAME` 类属性驱动模型名构造、音色过滤、设计音色判断，子类只需声明模型前缀即可接入
  - `get_docs_for_voice()` 自动根据 `MODEL_NAME` 分段计算 `vd` 位置，兼容 Qwen（8 段，vd 在索引 5）与 CosyVoice（6 段，vd 在索引 3）的设计音色 ID 格式差异
  - `_extract_model_from_voice_id()` 从音色 ID 中提取 `flash`/`plus` 后缀，供 `call_api()` 自动匹配模型版本
  - 统一管理工具 Schema、参数校验、API 调用、音频下载及音色管理（创建/列表/删除）逻辑
  - 补充缺失的 pitch 参数

- **配置 Schema 新增 `bailian_cosyvoice_v3_5` 模板** (`_conf_schema.json`)：
  - 新增供应商配置模板，`voice` 字段默认值为空并添加提示："CosyVoice v3.5 不支持系统音色，请使用声音复刻或声音设计生成的音色 ID"
  - `hint` 标注："不支持情感标签，支持指令控制 (仅支持复刻/设计音色)"

- **新增 CosyVoice v3.5 能力文档** (`docs/bailian_cosyvoice_v3_5.md` 与 `docs/bailian_cosyvoice_v3_5_design.md`)：
  - 标准文档：移除情感标签与富语言标签相关内容，语言列表更新为 12 种，明确 v3.5 不支持系统音色
  - 设计专用文档：标注"该类音色不支持方言控制"，移除方言相关示例
  - 两个文档的"你的任务"部分均适配 CosyVoice 能力（仅通过 `instruction` 描述情感/角色，不添加标签）

### Changed

- 重命名 `bailian_speech_synthesizer.py` 为 `_bailian_speech_synthesizer.py`，避免基类被 `ProviderFactory` 自动发现并误注册为独立适配器
- `bailian_qwen_audio_3_0_tts.py` 改为继承 `BailianSpeechSynthesizerAdapter`，仅声明 `MODEL_NAME = "qwen-audio-3.0-tts"`，移除重复代码

## [0.1.9] - 2026-08-29

### Changed

- 历史对话改为按照 x 条 user 消息获取，替换原先粗糙地按照 2x 条消息获取
- 完善 Doc Strings 和类型注解
- 修改插件名为标准格式

## [0.1.8] - 2026-08-24

### Added

- 百炼 Qwen Audio 3.0 TTS 支持**声音设计**（Voice Design）功能：
  - 新增声音设计专用文档 `docs/bailian_qwen_audio_3_0_tts_design.md`，去除方言支持说明（设计音色不支持方言）
  - `create_voice()` 支持 `mode` 参数，区分 `clone`（声音复刻）与 `design`（声音设计）
  - 实现 `_create_voice_by_design()` 调用百炼 `voice-enrollment` / `create_voice` API
  - 音色识别改用精确 split 判断：设计音色 ID 按 `-` 分割后长度为 8 且第 6 段为 `vd`，避免复刻音色 prefix 含 `vd` 时被误判
- 前端音色管理页新增 **"🎨 声音设计"** 选项卡：
  - 支持自然语言声音描述（voice_prompt）和预览文本（preview_text）输入
  - 字符数校验：汉字按 2 字符计算，voice_prompt ≤ 500 字符，preview_text 15 ~ 200 字符
  - 创建成功后弹出预览模态框，支持在线试听、保留或删除
  - 预览模态框内嵌删除确认流程，避免沙盒环境 `confirm()` 被拦截
- 声音描述输入框添加帮助链接，点击复制链接到剪贴板
- 恢复音色列表的独立预览功能（与设计模式预览分离）

### Changed

- `base.py` 新增 `get_docs_for_voice()` 默认方法，供适配器根据音色 ID 动态选择文档
- `tts_service.py` 在合成时调用 `get_docs_for_voice()` 获取对应文档
- 前端按钮样式优化：新增 `btn-success` 和 `btn-secondary` 类，悬停有反馈
- 公网 IPv4 提示框适配深色模式
- 音色列表中的设计音色显示 "设计" 标签

## [0.1.7] - 2026-08-24

### Added

- 向提示词中加入人格信息

## [0.1.6] - 2026-08-22

### Added

- 提供函数工具方式调用 TTS

### Changed

- 重构 `main.py`，将 TTS 逻辑拆分到 `src/tts_service.py` 中，避免 tools.py 回调 main.py

## [0.1.5] - 2026-08-20

### Changed

- 未配置提供商时将不会注入 TTS 提示词
- 优化 bailian_qwen_audio_3_0_tts 模板布局减少重复代码
- 增强 bailian_qwen_audio_3_0_tts 模板配置项的校验
- 引入 ESLint 提供代码质量检查

## [0.1.4] - 2026-08-19

### Added

- 新增临时文件服务器 `src/file_server.py` (基于 aiohttp)：`TempFileServer` 绑定 `0.0.0.0:internal_port` 提供单文件下载服务，支持按扩展名返回对应 MIME 类型（wav/mp3/m4a 等）
- `main.py` 新增 Web API：
  - `POST /upload`：上传音频文件 (仅允许 wav/mp3/m4a)，以 `upload_{时间戳}{扩展名}` 生成唯一 file_id 返回。
  - `POST /start_file_server`：按 `file_id` + `internal_port` 启动临时文件服务器。
  - `POST /stop_file_server`：停止服务器并删除对应的临时上传文件。
  - `POST /voice/preview`：音色试听——用指定 voice_id 合成语音，以 Base64 返回音频数据。
- 前端 `bailian_qwen_audio_3_0_tts.js` 新增音色创建双模式选项卡：上传音频文件（需公网 IPv4 + 端口转发）与公网音频 URL，两块表单独立校验。
- 前端新增音色预览模态框：输入自定义文本，调用 `/voice/preview` 获取 Base64 音频并直接播放。
- `providers/bailian_qwen_audio_3_0_tts.py` 支持从 `raw_params` 覆盖 voice，并从音色 ID 自动推断模型版本（flash/plus）

### Changed

- 前端改用 Vue 的 UMD 版本，直接通过 `<script>` 标签引入避免 CDN 加载问题。
- 前端所有 Web API 调用统一走 `AstrBotPluginPage` bridge (含文件上传 `bridge.upload`)，绕开 Pages 的 asset_token 鉴权与跨域限制。
- `main.py` 的音频下载目录改为插件数据目录 `plugin_data/tts_enhancer/audio`，由 `_data_dir` 注入适配器。
- 上传文件的唯一文件名不再包含原始文件名，避免 URL 编码问题。
- 修正 `start_file_server` 路由描述与实际行为的一致性。
- 优化 `list_voices`/`delete_voice`/`preview_voice` 的错误提示（"无法创建适配器" → "无法创建适配器，请检查配置"）

## [0.1.3] - 2026-08-18

### Added

- 新增音色管理 Web API 路由 (`main.py`)：
  - `GET /tts_enhancer/providers`：按 `template_key` 分组返回已配置的供应商列表，API Key 脱敏。
  - `POST /tts_enhancer/voice/create`：创建音色，按 `entry_id` 路由到对应适配器的 `create_voice()`。
  - `POST /tts_enhancer/voice/list`：查询音色列表，路由至适配器的 `list_voice()`。
  - `POST /tts_enhancer/voice/delete`：删除音色，路由至适配器的 `delete_voice()`。
- `providers/base.py` 新增音色管理抽象方法：`create_voice()`、`list_voice()`、`delete_voice()`，默认抛出 `NotImplementedError`，由各供应商适配器自行实现。
- `providers/bailian_qwen_audio_3_0_tts.py` 实现百炼音色管理：
  - `create_voice()`：调用百炼 `voice-enrollment` / `create_voice` API，支持 `audio_url`、`prefix`、`language_hints`、`enable_volume_normalization`、`enable_preprocess` 等参数。
  - `list_voice()`：调用 `list_voice` API，仅返回 `qwen-audio-3.0-tts` 开头的音色列表。
  - `delete_voice()`：调用 `delete_voice` API 删除指定音色。
- 新增音色管理 Pages 前端 (`pages/tts_manager/`)：
  - `index.html`：Vue 3 应用骨架，动态渲染供应商选项卡。
  - `app.js`：应用入口，按供应商模板分组配置，管理当前编辑的供应商。
  - `components/bailian_qwen_audio_3_0_tts.js`：百炼专属配置组件，包含 `audio_url`、`prefix`、`enable_preprocess` 等字段，并支持音色列表查询。

## [0.1.2] - 2026-08-16

### Changed

- `main.py` 精简为入口层 (`__init__` / `_register_routes`)，业务逻辑拆到 `src/config.py`、`src/tts_parser.py`、`src/sub_agent.py`。
- 为 `on_llm_req`、`on_decorate`、`_get_context_messages`、`_synthesize`、`_process_tts_text` 补充了符合 PEP 257 的 docstring，明确 Args / Returns。

## [0.1.1] - 2026-08-16

### Added

- 引入百炼 Qwen Audio 3.0 TTS 适配器 (`providers/bailian_qwen_audio_3_0_tts.py`)：
  - 继承 `BaseProviderAdapter`，基于 OpenAI 兼容协议调用 `qwen-audio-3.0-tts-*` 模型。
  - 在 `call_api()` 中调用 `validate_params` / `sanitize_params` 过滤非法参数（speed/pitch/volume 范围、voice 前缀）
  - `get_subagent_system_prompt()` 输出百炼专属 SubAgent 提示词。
- 新增 `providers/base.py`：定义 `BaseProviderAdapter` 抽象基类，提供 `call_api`、`validate_params`、`sanitize_params`、`parse_subagent_response` 等统一接口。
- 新增 `providers/__init__.py`：`ProviderFactory` 按 `__template_key` 自动实例化适配器。
- 新增 `docs/qwen_audio_3_0_tts.md`：百炼模型官方参数文档（speed/pitch/volume 范围、voice 枚举、voice_clone 配置）

### Changed

- 移除旧引擎 (`providers/tts_engine.py`)，统一改为 Adapter 架构。
- `_synthesize()` 调用链：`validate_params` 校验 → 失败时 `sanitize_params` 兜底清理 → SubAgent 上下文反馈重试。

## [0.1.0] - 2026-08-15

### Added

- 初始三层架构：主模型（LLM + TTS 提示词）→ SubAgent（tts_enhance 工具 + 文档）→ Provider Adapter（API 调用）
- `main.py` 实现事件钩子：`on_llm_req` (追加 TTS 提示词)、`on_decorate`（解析 `<tts>` 标签触发合成）
- `_synthesize()` 多供应商优先级遍历、降级逻辑 (无文档 → 纯文本)。
- `_get_context_messages()` 上下文窗口提取 (最近 N 条历史)。
- `src/config.py`：`TTSEnhancerConfig` 配置类（`tts_prompt`、`enable_enhance`、`context_window`、`dual_output` 等）
- `src/tts_parser.py`：`split_by_tts_tags()` 解析 `<tts>...</tts>` 标签。
- `src/sub_agent.py`：`TTSSubAgent` 调用 AstrBot 内置 Agent 框架。
- 支持 `Record.fromFileSystem` 音频消息输出。
