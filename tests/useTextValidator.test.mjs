// useTextValidator 字数统计与校验的单元测试（node --test，无需浏览器 / Vue）。
// 运行：node --test tests/useTextValidator.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {
    countChars,
    isHanChar,
    validateText,
} from '../pages/tts_studio/composables/useTextValidator.js';

test('常用汉字按 2 计，假名、谚文、全角标点、英文数字按 1 计', () => {
    assert.equal(countChars('你好'), 4);
    assert.equal(countChars('你好，世界！'), 10);
    assert.equal(countChars('こんにちは'), 5);
    assert.equal(countChars('안녕하세요'), 5);
    assert.equal(countChars('abc123'), 6);
    assert.equal(countChars('😀'), 1);
    assert.equal(countChars(''), 0);
    assert.equal(countChars(null), 0);
});

test('扩展区与兼容表意文字按 2 计，与后端 _is_han_char 对齐', () => {
    // 扩展 A：U+3400、U+3401
    assert.equal(countChars('\u3400\u3401'), 4);
    // 扩展 B/C/I/G 各一个（增补平面，charCodeAt 会误判，必须按码点）
    assert.equal(countChars('\u{20000}\u{2A700}\u{2EBF0}\u{30000}'), 8);
    // 兼容表意文字及兼容表意文字补充
    assert.equal(countChars('\uF900\u{2F800}'), 4);
    // 々、〇 保守按汉字计
    assert.equal(countChars('々〇'), 4);
    // 带方框 CJK 表意文字（Unicode 名称含 CJK UNIFIED IDEOGRAPH）
    assert.equal(countChars('\u{1F210}'), 2);
});

test('假名、全角标点、韩文谚文、扩展区非汉字符号不误判为汉字', () => {
    assert.equal(isHanChar('あ'), false);
    assert.equal(isHanChar('，'), false);
    assert.equal(isHanChar('안'), false);
    assert.equal(isHanChar('A'), false);
    assert.equal(isHanChar('\u{1F600}'), false); // emoji 不应吃掉高代理码点
    assert.equal(isHanChar('\u3400'), true);
    assert.equal(isHanChar('々'), true);
    assert.equal(isHanChar('〇'), true);
});

test('validateText 的上限校验使用与后端一致的加权计数', () => {
    // 251 个扩展 A 汉字 = 502，超过 500；250 个恰好 500 合法
    const over = validateText('\u3400'.repeat(251), { max: 500 });
    assert.equal(over.count, 502);
    assert.equal(over.valid, false);
    assert.match(over.error, /500/);

    const boundary = validateText('\u3400'.repeat(250), { max: 500 });
    assert.equal(boundary.count, 500);
    assert.equal(boundary.valid, true);

    // 全角标点与假名按 1 计：500 个假名合法
    assert.equal(validateText('あ'.repeat(500), { max: 500 }).valid, true);
});