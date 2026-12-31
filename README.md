<div align="center">
  <img src="logo.png" alt="TTS Enhancer" width="200"/>
</div>

[English](docs/en/README.md) · [Русский](docs/ru/README.md) · [日本語](docs/ja/README.md) · 简体中文

# AstrBot TTS Enhancer

> **让 AstrBot 的回复自然带上情感、方言与个性化声音，**  
> 解决"传统文本输入"与"TTS 供应商丰富能力"之间的不平衡，以高可插拔架构轻松接入任意语音服务。

[![AstrBot](https://img.shields.io/badge/AstrBot-%E2%89%A54.30.4-blueviolet)](https://github.com/AstrBotDevs/AstrBot)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/)
[![Version](https://img.shields.io/badge/version-v2.2.0-green)](CHANGELOG.md)

---

## 为什么需要它？

AstrBot 默认只能向 LLM 传递文本，但现代 TTS 服务早已不满足于"读文字"——它们支持调整音量、语调语速甚至情感标签、多语种和方言、音色克隆、声音设计……

传统调用方式只能扔进去一个 `text` 参数，这些能力全被浪费了。更麻烦的是，许多供应商只提供 API，没有易用的 UI 来管理音色克隆与设计。

**TTS Enhancer 为这种"不平衡"而生：**

- **高可插拔的多供应商架构** – 每个供应商独立实现适配器，互不干扰。
- **能力说明书机制** – 每个供应商配套一份 Markdown 文档，描述其支持的参数与用法，SubAgent 据此智能生成最优参数。
- **按需前端 UI** – 为缺乏 Web 界面的供应商提供可复用的管理组件；已有官方控制台的供应商可链接到官方资源，同时按 API 能力保留必要的插件内管理交互。

---

## 核心设计

### 1️⃣ 多供应商适配器（Provider Adapter）

每个 TTS 供应商只需继承 `TTSProviderAdapter` 抽象类（或已有的 `BailianSpeechSynthesizerAdapter`、`FishAudioAdapter` 等公共基类），实现：

- `get_tool_schema()` → 定义 Function Calling 的参数结构
- `get_subagent_system_prompt()` → 将能力说明书注入 SubAgent
- `call_api()` → 调用真实 API
- `create_voice()` / `query_voice()` / `list_voice()` / `delete_voice()` → 按供应商能力可选实现的音色管理接口

新增一个 Python 文件和一份 Markdown 文档即可让适配器被自动发现；完整接入通常还需要 `_conf_schema.json` 配置模板、四语言 i18n、按需注册前端组件，以及回归测试。

### 2️⃣ 能力说明书（Capability Docs）

每个供应商附带一份 `providers/docs/{template_key}.md` 文档，详细说明：

- 支持哪些参数（`instruction`, `volume`, `rate`, `pitch`, `language_hints`……）
- 情感标签列表、方言列表、使用示例
- 参数范围与默认值

SubAgent 在合成时会**动态读取这份文档**，根据对话上下文生成符合该供应商能力的参数，绝不越界。

### 3️⃣ 前端 UI：可复用组件 + 按需定制

插件提供了**可复用的前端组件**（`components/common/`），封装了音色管理的标准交互流程：

- `voice_creation_manager.js` – 通用音色复刻 / 设计管理基组件（按能力开关渲染表单与页签）、试听、列表、删除
- `bailian_speech_synthesizer.js` – 百炼系前端薄包装，注入百炼默认配置
- `voice_preview_modal.js` – 音色预览模态框，支持试听与保留/删除
- `delete_confirm_modal.js` – 删除确认模态框，避免沙盒环境 `confirm()` 被拦截
- `volcengine_seed_tts_3_0.js` – Seed TTS 3.0 手动复刻、单音色查询、槽位计费说明与官方资源入口

同时支持各供应商**自定义交互**（如 MiniMax 的「未激活音色 → 预览 → 决定激活」三段式流程）。

公共逻辑抽取为 `composables/`：

- `useAudioManager.js` – 全局音频播放控制单例
- `useTextValidator.js` – 文本字数校验（汉字 = 2 字符）
- `voiceCreation.js` – 复刻音频校验/编码与审核状态轮询
- `useClipboard.js` – 剪贴板操作
- `useToast.js` – 通知提示

页面级交互细节：

- **全局音量条** – 固定顶栏，模态框打开时仍可调节音量，试听无需退出模态框
- **进出场动画** – 页面 / 标签淡入、模态盒与 toast 轻弹入出；`prefers-reduced-motion` 下全部禁用
- **浮层架构** – 模态遮罩与 toast 一律 Teleport 到 body 并以 `vw/vh` 全屏，免疫页面动画的包含块 / 层叠副作用

具体到每个供应商：

- **需要前端界面** → 在 `pages/tts_studio/components/` 下编写或复用组件，并在 `app.js` 的 `componentMap` 中注册；显示名与页签能力由后端 `DISPLAY_NAME`、`capabilities.voice_management` 决定。
- **以官方 Web 控制台为主** → 组件内可配置官方资源外链；是否显示插件内管理页仍由后端能力元数据决定。
- **有特殊交互需求** → 可单独编写自定义组件（如 Seed TTS 3.0 的手动复刻、单音色查询与试听，或 MiniMax 音频列表、Hex 解码等）。

> 这种设计的初衷是：**为那些只有 API、没有 UI 的供应商补齐管理体验**，而非强制统一。

---

## 支持的供应商

| 供应商 | 模型 | 情感控制 | 系统音色 | 复刻 | 设计 | 方言 | 语种 | LaTeX |
|---|---|---|---|---|---|---|---|---|
| **百炼 Qwen Audio 3.0 TTS** | Flash / Plus | 富语言标签 + 自然语言指令 | ✅ | ✅ | ✅ | 21 种 | 16 种 | ✅ |
| **百炼 Qwen Audio 3.1 TTS** | Flash / Plus | 富语言标签 + 自然语言指令 | ✅ | ✅ | ✅ | 21 种 | 16 种 | ✅ |
| **百炼 Qwen Audio 4 TTS** | qwen-audio-4-tts（固定） | 23 控制 + 7 富语言标签 + `<strong>` 重音 + 自然语言指令 | ✅ | ✅ | ❌ | 24 种 + 7 口音 | 178 个语言/方言/口音代码 | ✅ |
| **百炼 CosyVoice v3.5** | Flash / Plus | 自然语言指令 | ❌ | ✅ | ✅ | 17 种 | 11 种 | ✅ |
| **MiniMax Speech 2.8** | HD / Turbo | 文本内联语气词 | ✅ | ✅ | ✅ | 粤语 | 39 种 | ✅ |
| **百炼 MiniMax Speech 2.8** | HD / Turbo | 文本内联语气词 | ✅ | ✅ | ✅ | 粤语 | 39 种 | ✅ |
| **小米 MiMo V2.5 TTS** | 预置音色 / 文本设计 / 音频复刻 | 富语言标签 + 自然语言指令 | ✅ | ✅ | ✅ | ✅ | 中文为主 | ❌ |
| **Google Gemini 3.8 Flash TTS** | Flash / Flash-Lite | 自然语言 style + 文本内联发声标记（`<laugh>`、`<sigh>`） | ✅ | ✅ | ✅ | ❌ | 多语种 | ❌ |
| **Fish Audio S2 Family** | s2.1-pro / s2-pro | 方括号情绪/自然语言描述（71 个参考标签，跨句切换） | ✅ | ✅ | ❌ | ❌ | 13 种 | ❌ |
| **Fish Audio S3** | s3-pro / s3-pro-free | 方括号情绪/自然语言描述（71 个参考标签）+ 7 个局部标签 | ✅ | ✅ | ❌ | ❌ | 68 种（四档） | ❌ |
| **Fish Audio Drama 3** | drama-3（固定） | 自然语言导演指令 + 音效停顿 + 7 个局部标签 | ✅ | ✅ | ❌ | ❌ | 多语种 | ❌ |
| **Eleven v4** | v4 / v4 Turbo | 方括号情绪标记 + `/IPA/` 发音 + 标点/音频标签停顿 | ✅ | ✅ | ✅ | 粤语 | 128 种 | ❌ |
| **StepFun StepAudio 3 TTS** | stepaudio-3-tts | `instruction` + `()` 内联指令 | ✅ | ✅ | ❌ | ❌ | 中文为主 | ❌ |
| **火山引擎 Seed TTS 3.0** | doubao-seed-tts-3.0（固定） | Inline Tag + 自然语言指令 | ✅ | ✅ | ✅（官方控制台） | 16 种 | 119 种 + auto | ❌ |
| **百炼 Qwen Audio 3.1 TTS Next** | qwen-audio-3.1-tts-next | 自然语言场景描述（音色 / 情绪 / 音效） | ❌ | ❌ | ❌ | ❌ | 中文、英文 | ❌ |

> 「语种」列为模型官方支持的语言总数，与插件侧的归一化覆盖无关；Fish S2 为 13 种，S3 为 68 种（四档），差异来自模型本身，不是统计口径不同。

> StepFun 的复刻音色为**只读预览**（在官方 playground 克隆后自动列出）；设计音色需前往官方工作台操作，插件内不做写操作。

> 百炼系 TTS（Qwen Audio 3.0 / 3.1 / 4、CosyVoice v3.5）的 `instruction` 上限为 **100 字符**：汉字（简体、繁体、日文汉字、韩文汉字）按 2 字符计，标点、字母、数字、假名、谚文等按 1 字符计。SubAgent 生成的超限指令会被校验拦截并要求精简；兜底路径按加权边界截断后再下发，不会把超限内容发给服务端。Qwen Audio 4 的方言与口音改用 `language_hints` 指定，`instruction` 仅用于情感、语气、角色和表达风格；复刻本期不发送 `language_hints` / `enable_preprocess` / `max_prompt_audio_length`。

> Fish Audio S3 的免费档 `s3-pro-free` 不支持调节语速/音量；需要这两项控制请选择 `s3-pro`。

> Seed TTS 3.0 的已有音色 ID 会复用账号内现有槽位；自定义音色 ID 属于后付费槽位，首次正式合成时才收取槽位费。插件提供手动复刻与单音色状态查询，音色设计跳转官方控制台；已购 Mega 音色槽位列表因使用不同的 OpenAPI 鉴权，暂不接入。

> MiMo V2.5 的复刻参考音频（Base64 后不超过 10MB）若超限会**自动截断**并提示，不会直接报错；与百炼音频生成的参考音频共用同一套缓存机制。

### 关于百炼音频生成（与其他供应商不同）

`qwen-audio-3.1-tts-next` 不是传统 TTS，而是**音频生成**：一次产出语音、音效与环境音，可构建完整的声音场景（单人旁白、广播剧、游戏台词等）。因此它的使用方式上表无法完整体现，需要单独说明：

- **输入是提示词，不是台词**：`tts_enhance` 工具的主字段是 `text_prompt`，由 SubAgent 把「说什么」和「怎么读 / 什么场景」写在同一段描述里；`volume` / `rate` 仅在用户明确要求整体调整时填写。
- **单说话人**：当前适配器只做单说话人，即使模型支持多人也不暴露多角色编排。
- **参考音频走配置项**：在供应商配置里以 `type: file` 上传参考音频（wav/mp3/ogg，最长 30 秒、Base64 后不超过 10MB），它决定音色，**不使用系统音色列表，也没有音色复刻 / 设计的管理页**。有无参考音频时 SubAgent 收到的写作说明不同：有参考音频用 `@voice1` 指代说话人，没有则必须用文字写明人物身份与音色。
- **超限自动处理**：参考音频过长或过大时自动截断并提示，不阻断合成。
- **音质设置**：`format` / `sample_rate` / `channels` 以及 MP3 的码率 / 音质选项在配置项中设定；`seed` 设为 `-1` 时每次随机生成。

> 多个供应商可以**同时配置并按 priority 回退**；每个供应商条目还可通过 `persona_id` **绑定到指定人格**，实现「不同人格使用不同音色」。

更多供应商（Edge TTS、GPT-SoVITS 等）正在规划中，欢迎社区贡献！

---

## 合成记录（可选）

插件会把每一次 TTS 合成结果（聊天语音 / 音色预览 / 设计试听 / Agent 主动发送等）落盘为一条「合成记录」，在统一的管理页（`pages/tts_studio`）内可回放、查看元数据并支持单条删除与一键清空。

- **存储分层（遵循 AstrBot 规范）**：元数据（来源 / 供应商 / 时间 / 文本 / 格式 / 时长 / 体积 / 增强参数）走官方 KV（按插件命名空间自动隔离，单 key `synthesis_index`）；音频二进制落 `plugin_data/synthesis_records/`，不进 KV。
- **保留策略**由配置项 `synthesis_record_max` 控制：`0` 或负数关闭落盘；正整数仅保留最近 N 份（不支持「不限制」），超出自动淘汰最旧记录及其音频文件。

## 长期记忆检索（LivingMemory，可选）

TTS Enhancer 通过 AstrBot 的插件间服务调用 LivingMemory 的 `memory-recall`，在合成语音前召回相关长期记忆，注入 SubAgent 作为语音风格判断的参考（例如用户稳定的语音偏好、对话背景），让语音更具「记忆感」。

需要 AstrBot ≥4.30.4、LivingMemory ≥2.17.0，并在 LivingMemory 管理面板「诊断 → 插件联动与 API」创建「插件 · 当前消息只读」授权，把一次性返回的凭证填入 `memory_retrieval_grant`。TTS 在当前消息处理期调用服务，无需填写会话 UMO 或人格 ID；作用域、白名单、人格与来源限制由 LivingMemory 按授权统一校验。

- `memory_retrieval_top_k`：单次召回条数，`0` = 关闭（默认）；服务端单次上限 20，超过按 20 处理。
- `memory_retrieval_grant`：LivingMemory 读取凭证（密文输入），在「插件联动与 API」创建「插件 · 当前消息只读」授权后获得；未填写则跳过记忆召回。
- `memory_retrieval_query_strategy`：检索关键词来源。`user_message` 用待合成文本；`prefix` 用固定前缀（避免把与朗读无关的待合成文本拼进检索、召回噪声）。
- `memory_retrieval_prefix`：固定检索前缀，仅在 `prefix` 策略下显示并生效。
- 全程优雅降级：LivingMemory 未安装 / 未启用 / 版本不支持、授权缺失或失效、Embedding Provider 缺失或调用异常时自动跳过，不影响 TTS 合成。

## 快速开始

1. **安装插件**  
   AstrBot 插件市场搜索并安装

2. **配置供应商**  
   插件配置 → 添加至少一个供应商。

3. **让模型输出 `<tts>` 标签**  
   主模型在回复中包裹 `<tts>要合成的文本</tts>`，插件将自动处理并发送语音消息。

4. **使用 Tool 调用**  
   插件已注册 `send_voice_to_user` 工具，模型可主动决定何时发语音，无需标签。

---

## 配置项（精简）

```yaml
enable_enhance: true              # 启用 SubAgent 自动增强
enhance_llm_provider: ""          # 用于增强的模型（为了省钱可以选择能力稍差的便宜甚至免费模型）
context_window: 10                # 上下文轮次
dual_output: false                # 同时输出文本和语音
# ---- 长期记忆检索（LivingMemory，可选）----
memory_retrieval_top_k: 0         # 召回条数（0=关闭，服务端上限 20）
memory_retrieval_grant: ""        # LivingMemory「插件 · 当前消息只读」授权凭证
memory_retrieval_query_strategy: "user_message"  # 关键词来源：user_message / prefix
memory_retrieval_prefix: "用户语音偏好"  # 固定检索前缀（仅 prefix 策略生效）
page_background: []               # 管理页背景图（file 类型，留空=不显示）
page_background_opacity: 0.5       # 背景图不透明度（0~1，仅配置了背景图时生效）
page_background_blur: 0            # 背景图模糊度（0~30px，仅配置了背景图时生效）
synthesis_record_max: 50           # 合成记录最多保留份数（0 或负数=关闭；正整数=保留最近 N 份；不支持不限制）
providers:                        # 供应商列表（支持多个回退）
  - __template_key: bailian_qwen_audio_3_0_tts
    display_name: "我的语音"
    priority: 0
    persona_id: ""                # 绑定人格（可选，留空为通用兜底音色）
    api_key: "sk-..."
    workspace_id: "ws-..."
    model: "flash"
    voice: "longanhuan_v3.6"
    timeout: 60
```

详细配置项说明请参考插件配置页面的帮助信息。

---

## 架构一览

```
┌─────────────────────────────────────────────────────────────┐
│ [主模型]  输出 "<tts>今天天气真好</tts>"                     │
│   - GoogleGemini3_8FlashTTSAdapter                          │
│   - FishAudioS2Adapter                                      │
│   - FishAudioS3Adapter                                      │
│   - FishAudioDrama3Adapter                                  │
│   - StepfunStepaudio3TtsAdapter                              │
│   - ElevenLabsV4Adapter                                     │
│   - VolcengineSeedTts30Adapter                              │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ [TTS Enhancer 插件]                                         │
│   1. 解析 <tts> 标签                                        │
│   2. 获取最近上下文（窗口大小可配）                          │
│   3. 构造 SubAgent 提示（含供应商能力说明书）                │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ [SubAgent]  调用 tts_enhance 工具                           │
│   输出结构化参数：{ text, instruction, volume, rate, pitch,  │
│                     language_hints, instructions,           │
│                     language_code }（按供应商能力选用）      │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ [Provider Adapter]  校验参数 → 调 API → 下载音频            │
│   - BailianQwenAudio3_0TTSAdapter                           │
│   - BailianQwenAudio3_1TTSAdapter                           │
│   - BailianCosyVoiceV3_5Adapter                             │
│   - MinimaxSpeech2_8Adapter                                 │
│   - BailianMinimaxSpeech2_8Adapter                          │
│   - MimoV2_5TTSAdapter                                      │
│   - GoogleGemini3_8FlashTTSAdapter                          │
│   - FishAudioS2Adapter                                      │
│   - FishAudioS3Adapter                                      │
│   - FishAudioDrama3Adapter                                  │
│   - StepfunStepaudio3TtsAdapter                              │
│   - ElevenLabsV4Adapter                                     │
│   - VolcengineSeedTts30Adapter                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 贡献指南

欢迎新增 TTS 供应商！只需几步：

1. **编写适配器**：在 `providers/` 下新建 `<vendor>_<model>.py`，继承 `TTSProviderAdapter` 或已有的公共基类，并按需实现音色管理接口。
2. **撰写能力说明书**：创建 `providers/docs/<template_key>.md`，包含 `## 你的任务` 标题，详细描述参数、标签、示例。
3. **添加配置模板**：在 `_conf_schema.json` 中补充供应商配置项。
4. **同步四语言文案**：更新 `.astrbot-plugin/i18n/` 下的 `zh-CN.json`、`en-US.json`、`ja-JP.json` 和 `ru-RU.json`，保持键集合一致。
5. **前端接入（按需）**：
   - 需要 UI：在 `pages/tts_studio/components/` 下新建或复用 Vue 组件，并在 `app.js` 的 `componentMap` 中注册。
   - 官方控制台入口：在自定义组件中配置外链；管理页是否显示由后端 `capabilities.voice_management` 决定。
   - 特殊交互：独立编写组件，例如 Seed TTS 3.0 的复刻、查询与试听流程。
6. **补充测试**：覆盖适配器请求、参数校验、前端契约与 i18n 漂移，并运行完整回归。

所有新增适配器会被工厂自动发现；完整上线还需同步配置、四语文案、按需前端和测试。

---

## 文档与更新

- [CHANGELOG.md](CHANGELOG.md) – 完整版本记录
- **架构文档** [docs/zh/ARCHITECTURE.md](docs/zh/ARCHITECTURE.md) – 设计目标、整体分层、请求生命周期、核心模块、适配器体系、人格路由、安全设计等
- **开发指南** [docs/zh/DEVELOPMENT.md](docs/zh/DEVELOPMENT.md) – 环境准备、新增供应商清单、适配器开发、前端接入、测试规范、发布流程
- **已知限制与上游责任** [docs/zh/KNOWN_LIMITATIONS.md](docs/zh/KNOWN_LIMITATIONS.md) – 设计取舍 / 上游担保 / 不可达项的处置与绿测守卫
- 其他语言 README：[English](docs/en/README.md) · [Русский](docs/ru/README.md) · [日本語](docs/ja/README.md)
- 能力说明书样例：
  - `providers/docs/bailian_qwen_audio_3_0_tts.md`
  - `providers/docs/bailian_qwen_audio_3_1_tts.md`
  - `providers/docs/bailian_qwen_audio_4_tts.md`
  - `providers/docs/bailian_cosyvoice_v3_5.md`
  - `providers/docs/minimax_speech_2_8.md`
  - `providers/docs/mimo_v2_5_tts.md`
  - `providers/docs/mimo_v2_5_tts_preset.md`
  - [Fish Audio S2 能力说明](providers/docs/fish_audio_s2.md)
  - [Fish Audio S3 能力说明](providers/docs/fish_audio_s3.md)
  - [Fish Audio Drama 3 能力说明](providers/docs/fish_audio_drama_3.md)
  - [火山引擎 Seed TTS 3.0 能力说明](providers/docs/volcengine_seed_tts_3_0.md)

## 许可

GNU Affero General Public License v3.0 – 详见 [LICENSE](LICENSE)
