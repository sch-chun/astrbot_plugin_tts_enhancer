"""Fish Audio S3 / S3 Free TTS 适配器。"""

from typing import Any

from ._fish_audio import MAX_SPEED, MIN_SPEED, FishAudioAdapter

S3_MODELS = ("s3-pro", "s3-pro-free")


class FishAudioS3Adapter(FishAudioAdapter):
    DISPLAY_NAME = "Fish Audio S3"
    SUPPORTED_MODELS = S3_MODELS
    DEFAULT_MODEL = "s3-pro-free"
    DEFAULT_LATENCY = "balanced"
    # 官方模型卡明确免费档不支持 low；实测 200 不代表参数真的生效，故不提供。
    ALLOWED_LATENCIES = ("balanced", "normal")
    SEND_SAMPLING_PARAMS = False
    SEND_CHUNKING_PARAMS = False

    def get_tool_schema(self) -> Any:
        free = self.is_free_tier()
        prosody_hint = (
            "需要局部快慢或强弱时用成对标签或文本标记表达；语言用 language 字段控制。"
            if free
            else "语速、音量与语言用对应字段控制。"
        )
        properties: dict[str, Any] = {
            "text": {
                "type": "string",
                "description": (
                    "合成文本。情绪/风格标记直接写进文本，"
                    "如 '[happy] 今天天气真好'、'[angry][shouting] 出去！'；"
                    "支持自然语言描述（'[warm and happy]'）与多标记组合（每句最多约 3 个）；"
                    "局部可用 <whisper>...</whisper> 等 7 个成对标签。"
                ),
            },
        }
        if not free:
            properties["speed"] = {
                "type": "number",
                "description": f"语速，范围 {MIN_SPEED}~{MAX_SPEED}，默认 1.0。",
            }
            properties["volume"] = {
                "type": "number",
                "description": "音量，单位 dB，默认 0；正数更响、负数更轻。",
            }
        properties["language"] = {
            "type": "string",
            "description": (
                "BCP-47 语言标签，仅控制数字/日期/单位的口语化读法，"
                "不改变口音或音质；纯日文文本请传 'ja'。"
            ),
        }
        return self.build_enhance_tool(
            "为 Fish Audio S3 语音合成提供增强参数。"
            "情绪/风格请用方括号标记直接写进 text（如 [happy]、[warm and happy]），"
            "可跨句改变；只想改几个词时用成对标签：<whisper>、<emphasis>、<soft>、"
            "<fast>、<slow>、<stress>、<forceful>。"
            "音效或停顿可用 [laughing]、[break]、[long-break] 等标记；"
            f"{prosody_hint}"
            "官方参考标签枚举："
            "基础情绪 [happy]、[sad]、[angry]、[excited]、[calm]、[nervous]、"
            "[confident]、[surprised]、[satisfied]、[delighted]、[scared]、"
            "[worried]、[upset]、[frustrated]、[depressed]、[empathetic]、"
            "[embarrassed]、[disgusted]、[moved]、[proud]、[relaxed]、"
            "[grateful]、[curious]、[sarcastic]；"
            "高级情绪 [disdainful]、[unhappy]、[anxious]、[hysterical]、"
            "[indifferent]、[uncertain]、[doubtful]、[confused]、[disappointed]、"
            "[regretful]、[guilty]、[ashamed]、[jealous]、[envious]、[hopeful]、"
            "[optimistic]、[pessimistic]、[nostalgic]、[lonely]、[bored]、"
            "[contemptuous]、[sympathetic]、[compassionate]、[determined]、[resigned]；"
            "语调 [in a hurry tone]、[shouting]、[screaming]、[whispering]、"
            "[soft tone]、[emphasis]；"
            "音效 [laughing]、[chuckling]、[sobbing]、[crying loudly]、[sighing]、"
            "[groaning]、[panting]、[gasping]、[yawning]、[snoring]、[clear throat]；"
            "氛围与停顿 [audience laughing]、[background laughter]、[crowd laughing]、"
            "[break]、[long-break]。以上为参考枚举，仍可写自然语言描述。",
            {
                "type": "object",
                "properties": properties,
                "required": ["text"],
            },
        )

    def get_subagent_system_prompt(self) -> str:
        prosody_lines = ""
        if not self.is_free_tier():
            prosody_lines = (
                f"- speed 可选，语速 {MIN_SPEED}~{MAX_SPEED}；\n"
                "- volume 可选，音量 dB（默认 0，正数更响、负数更轻）；\n"
            )
        return (
            "你是语音合成参数优化助手，负责为 Fish Audio S3 准备合成参数。"
            "S3 通过文本内联方括号标记表达情绪与风格，并支持 7 个局部成对标签。"
            "请调用 `tts_enhance` 工具：\n"
            "- text 必填，为待合成文本；情绪/风格标记（如 [happy]、[warm and happy]）"
            "直接写进 text，可跨句改变，每句最多约 3 个；\n"
            "- 只改局部词句时用成对标签：<whisper>、<emphasis>、<soft>、<fast>、"
            "<slow>、<stress>、<forceful>；\n"
            "- 笑声、叹气等音效和 [break]/[long-break] 停顿放在实际发生的位置；\n"
            "- 可直接送含 Markdown 的文本，但不要使用 [文字](/相对路径) 链接"
            "（实测会把路径读出来）；\n"
            f"{prosody_lines}"
            "- language 可选，BCP-47 标签，仅控制数字/日期/单位读法；"
            "纯日文文本请传 'ja'。\n"
            "根据对话内容与情绪，为合适的句子加 [标记] 来表达语气/情绪。"
            "直接调用工具，不要额外解释。\n\n"
            "参考能力说明：\n"
            f"{self.docs_content}"
        )
