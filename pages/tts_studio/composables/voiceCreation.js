// 音色创建通用工具：复刻音频文件校验/编码与创建后的审核状态轮询。
// 与 Vue 组件解耦，供任意音色管理面板复用。

export const MAX_CLONE_AUDIO_BYTES = 10 * 1024 * 1024;

export const CLONE_AUDIO_MIME_BY_EXTENSION = Object.freeze({
    wav: 'audio/wav',
    mp3: 'audio/mpeg',
    m4a: 'audio/mp4',
});

export function getCloneAudioMimeType(file) {
    const extension = file.name.split('.').pop()?.toLowerCase() || '';
    return CLONE_AUDIO_MIME_BY_EXTENSION[extension] || '';
}

export function validateCloneAudioFile(file, messages = {}) {
    const mimeType = getCloneAudioMimeType(file);
    if (!mimeType) {
        throw new Error(messages.onlyExt || '仅支持 wav、mp3、m4a 音频文件');
    }
    if (!file.size) {
        throw new Error(messages.empty || '音频文件不能为空');
    }
    if (file.size > MAX_CLONE_AUDIO_BYTES) {
        throw new Error(messages.tooLarge || '音频文件不得超过 10MB');
    }
    return mimeType;
}

export function encodeAudioAsDataUrl(file, mimeType, messages = {}) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error(messages.readFail || '读取音频文件失败'));
        reader.onload = () => {
            const rawDataUrl = String(reader.result || '');
            const separatorIndex = rawDataUrl.indexOf(',');
            if (separatorIndex < 0 || separatorIndex === rawDataUrl.length - 1) {
                reject(new Error(messages.encodeFail || '音频文件编码失败'));
                return;
            }
            resolve(`data:${mimeType};base64,${rawDataUrl.slice(separatorIndex + 1)}`);
        };
        reader.readAsDataURL(file);
    });
}

export function createVoiceStatusPoller(apiPost, options = {}) {
    const intervalMs = options.intervalMs || 3000;
    const timeoutMs = options.timeoutMs || 125000;
    const unsupportedMarker = options.unsupportedMarker || '不支持查询音色状态';
    let pollToken = 0;
    let currentTimer = null;

    function stop() {
        pollToken++;
        if (currentTimer) {
            clearTimeout(currentTimer);
            currentTimer = null;
        }
    }

    // 轮询 /voice/query 直到 OK / UNDEPLOYED / 超时 / 供应商不支持。终态时 resolve。
    function poll(entryId, voiceId, callbacks = {}) {
        return new Promise((resolve) => {
            const myToken = ++pollToken;
            const deadline = Date.now() + timeoutMs;
            const tick = async () => {
                if (myToken !== pollToken) { resolve(); return; }
                try {
                    const res = await apiPost('voice/query', {
                        entry_id: entryId,
                        voice_id: voiceId,
                    });
                    const status = res && res.status;
                    if (callbacks.onUpdate) callbacks.onUpdate(status);
                    if (status === 'OK') {
                        stop();
                        if (callbacks.onDone) callbacks.onDone('OK');
                        resolve();
                        return;
                    }
                    if (status === 'UNDEPLOYED') {
                        stop();
                        if (callbacks.onError) callbacks.onError('UNDEPLOYED');
                        resolve();
                        return;
                    }
                } catch (e) {
                    const msg = (e && e.message) ? e.message : '';
                    if (msg.indexOf(unsupportedMarker) !== -1) {
                        stop();
                        if (callbacks.onUnsupported) callbacks.onUnsupported();
                        resolve();
                        return;
                    }
                    console.warn('查询音色状态失败，将重试:', e);
                }
                if (Date.now() > deadline) {
                    stop();
                    if (callbacks.onTimeout) callbacks.onTimeout();
                    resolve();
                    return;
                }
                if (myToken === pollToken) {
                    currentTimer = setTimeout(tick, intervalMs);
                }
            };
            tick();
        });
    }

    return { poll, stop };
}
