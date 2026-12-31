import BailianSpeechSynthesizer from './common/bailian_speech_synthesizer.js';

export default {
    name: 'BailianQwenAudio4',
    props: ['entries', 'bridge', 'templateKey'],
    components: { BailianSpeechSynthesizer },
    setup(props) {
        const t = (k, fb) => props.bridge && props.bridge.t
            ? props.bridge.t('views.tts_studio.components.' + k, fb)
            : fb;
        const config = {
            displayName: '百炼 Qwen Audio 4 TTS',
            // 复刻本期不支持 language_hints / enable_preprocess / max_prompt_audio_length
            supportedLanguages: [],
            availableModels: ['qwen-audio-4-tts'],
            modelLabels: { 'qwen-audio-4-tts': 'Qwen Audio 4' },
            supportsSystemVoices: true,
            supportsVoiceDesign: false,
            cloneLanguageHints: false,
            clonePreprocess: false,
            cloneMaxPromptAudioLength: false,
            systemVoiceHelpLink: 'https://help.aliyun.com/zh/model-studio/qwen-audio-tts-voice-list',
            designHelpLink: '',
            systemVoiceLinks: [
                {
                    label: t('sysVoiceList', '系统音色列表'),
                    url: 'https://help.aliyun.com/zh/model-studio/qwen-audio-tts-voice-list',
                },
            ],
        };
        return { config };
    },
    template: /*html*/ `
        <BailianSpeechSynthesizer
            :entries="entries"
            :bridge="bridge"
            :templateKey="templateKey"
            :providerConfig="config"
        />
    `,
};
