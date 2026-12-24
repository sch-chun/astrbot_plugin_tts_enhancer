// 统一的文本字数校验工具
//
// 计数规则：汉字按 2 字符计算，其余字符按 1 字符计算。
// 汉字范围与后端 providers/_bailian_speech_synthesizer.py 的 _is_han_char 对齐：
// CJK 统一表意文字（主区 + 扩展 A~I）、兼容表意文字及带方框 CJK 表意文字；
// 「々」（U+3005）与「〇」（U+3007）保守按汉字计。
//
// 统一报错文案：
//   必填未填 → `{label}不能为空`
//   低于下限 → `{label}不能少于 {min} 字符（当前 {count} 字符）`
//   超出上限 → `{label}不能超过 {max} 字符（当前 {count} 字符）`

// 与后端 unicodedata.name 含 "CJK UNIFIED IDEOGRAPH" / "CJK COMPATIBILITY IDEOGRAPH"
// 的判定保持一致，使用码点区间以正确覆盖扩展区的增补平面字符。
const HAN_RANGES = [
    [0x3005, 0x3005], // 々
    [0x3007, 0x3007], // 〇
    [0x3400, 0x4dbf], // CJK 统一表意文字扩展 A
    [0x4e00, 0x9fff], // CJK 统一表意文字（主区）
    [0xf900, 0xfaff], // CJK 兼容表意文字
    [0x1f210, 0x1f248], // 带方框 CJK 表意文字
    [0x20000, 0x2a6df], // 扩展 B
    [0x2a700, 0x2ee5f], // 扩展 C、D、E、F、I
    [0x2f800, 0x2fa1f], // CJK 兼容表意文字补充
    [0x30000, 0x323af], // 扩展 G、H
];

/** 判断单个字符是否为计数口径中的「汉字」（入参为 for...of 产出的完整码点字符） */
export function isHanChar(char) {
    const cp = char.codePointAt(0);
    if (cp === undefined) return false;
    for (const [start, end] of HAN_RANGES) {
        if (cp >= start && cp <= end) return true;
    }
    return false;
}

/** 统计文本字符数（汉字按 2 字符，其他按 1 字符） */
export function countChars(text) {
    if (!text) return 0;
    let count = 0;
    for (const char of text) {
        count += isHanChar(char) ? 2 : 1;
    }
    return count;
}

/**
 * 校验文本长度
 * @param {string} text
 * @param {Object}  [options]
 * @param {string}  [options.label='文本']   字段名，用于错误提示
 * @param {number}  [options.min]            最小字符数（含）
 * @param {number}  [options.max]            最大字符数（含）
 * @param {boolean} [options.required=false] 是否必填（为空时报错）
 * @param {Object}  [options.messages] 可选 i18n 报错模板：
 *        { empty:(label)=>string, min:(label,min,count)=>string, max:(label,max,count)=>string }
 *        不传则使用内置中文模板（保持向后兼容，其他调用方无需改动）。
 * @returns {{ valid: boolean, error: string, count: number }}
 */
export function validateText(text, options = {}) {
    const {
        label = '文本',
        min,
        max,
        required = false,
        messages = null,
    } = options;

    // i18n 模板：优先用调用方传入的 messages，否则回退到中文
    const tpl = messages || {
        empty: (l) => `${l}不能为空`,
        min: (l, m, c) => `${l}不能少于 ${m} 字符（当前 ${c} 字符）`,
        max: (l, m, c) => `${l}不能超过 ${m} 字符（当前 ${c} 字符）`,
    };

    const raw = typeof text === 'string' ? text : (text == null ? '' : String(text));
    const value = raw.trim();
    const count = countChars(raw);

    // 空值处理
    if (!value) {
        if (required) {
            return { valid: false, error: tpl.empty(label), count };
        }
        // 非必填且为空 → 不参与长度校验，视为合法
        return { valid: true, error: '', count };
    }

    if (typeof min === 'number' && count < min) {
        return {
            valid: false,
            error: tpl.min(label, min, count),
            count,
        };
    }

    if (typeof max === 'number' && count > max) {
        return {
            valid: false,
            error: tpl.max(label, max, count),
            count,
        };
    }

    return { valid: true, error: '', count };
}
