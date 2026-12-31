import VoiceCreationManager from './voice_creation_manager.js';

// 百炼系供应商前端适配层：仅提供百炼默认展示配置，具体能力差异由
// 各供应商包装组件通过 providerConfig 声明，不再在公共组件里堆叠模型特判。
export default {
    name: 'BailianSpeechSynthesizer',
    props: ['entries', 'bridge', 'templateKey', 'providerConfig'],
    components: { VoiceCreationManager },
    setup(props) {
        const defaults = {
            displayName: '百炼 TTS',
            supportedLanguages: [
                'zh', 'en', 'fr', 'de', 'ja', 'ko', 'ru', 'pt', 'th', 'id', 'vi',
            ],
            supportsSystemVoices: true,
            systemVoiceHelpLink: '',
            designHelpLink: 'https://help.aliyun.com/zh/model-studio/voice-design-user-guide',
            availableModels: ['flash', 'plus'],
        };
        const mergedConfig = Vue.computed(() => ({
            ...defaults,
            ...(props.providerConfig || {}),
        }));
        return { mergedConfig };
    },
    template: /*html*/ `
        <VoiceCreationManager
            :entries="entries"
            :bridge="bridge"
            :templateKey="templateKey"
            :providerConfig="mergedConfig"
        />
    `,
};
