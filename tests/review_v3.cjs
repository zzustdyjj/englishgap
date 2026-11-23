// node tests/review_v3.cjs —— 复习排期 v3：当天重练 + 按天台阶 + 毕业
const assert = require("node:assert/strict");
const R = require("../static/core/review-v3.js");
const card = (id, learnedOn, extra = {}) => ({ id, learnedOn, ...extra });
const deck = [...Array.from({ length: 25 }, (_, i) => card(i + 1, "2026-11-20")), card(100, "2026-11-01")];
let s = R.create(); let now = 0;
s.cards[100] = { level: 2, due: "2026-11-22", reps: 3, lapses: 0, last: "2026-11-15" };
const es = R.plan(s, deck, "2026-11-23");
assert.equal(es[0].id, 100, "到期的旧卡在前");
assert.equal(es.filter(e => e.kind === "new").length, 20, "新卡每天最多 20 张");
// 旧卡记得：进一级（7 → 15 天）
let r = R.pass(s, 0, "2026-11-23", now);
assert.equal(s.cards[100].level, 3); assert.equal(s.cards[100].due, "2026-12-08"); assert.equal(r.text, "15 天后见");
// 新卡第一次就记得：3 天后
R.pass(s, 1, "2026-11-23", now);
assert.equal(s.cards[es[1].id].level, 1); assert.equal(s.cards[es[1].id].due, "2026-11-26");
// 新卡还不熟：明天开始；当天隔开 4 张再来
const id2 = es[2].id;
R.again(s, 2, "2026-11-23", now);
assert.equal(s.cards[id2].due, "2026-11-24");
assert.equal(s.today.entries[7].id, id2, "隔开 4 张再出"); assert.equal(s.today.entries[7].kind, "again");
// 下一张跳过还没到时间的重练卡
for (let i = 3; i < 7; i++) R.pass(s, i, "2026-11-23", now);
assert.notEqual(R.next(s, 6, now), 7, "1 分钟没到，先出后面的");
assert.equal(R.next(s, 6, now + 61e3), 7, "到时间了就出");
// 重练第一步过了 → 10 分钟后再来；第二步过了 → 今天放走
R.pass(s, 7, "2026-11-23", now + 61e3);
const last = s.today.entries.length - 1;
assert.equal(s.today.entries[last].step, 1);
R.pass(s, last, "2026-11-23", now + 700e3);
assert.equal(s.cards[id2].due, "2026-11-24", "重练不改按天的安排");
// 全部翻完以外：其余都没到时间时，20 分钟内的提前出
// 旧卡忘了：退两级
s.cards[100] = { level: 4, due: "2026-11-23", reps: 5, lapses: 0, last: "2026-10-24" };
s.today.entries.push({ id: 100, kind: "review", res: null });
R.again(s, s.today.entries.length - 1, "2026-11-23", now);
assert.equal(s.cards[100].level, 2); assert.equal(s.cards[100].due, "2026-11-30"); assert.equal(s.cards[100].lapses, 1);
// 划过去算记得，回来改成还不熟：按改之前的算
const s2 = R.create(); s2.cards[5] = { level: 3, due: "2026-11-23", reps: 4, lapses: 0, last: null };
R.plan(s2, [card(5, "2026-10-01")], "2026-11-23");
R.pass(s2, 0, "2026-11-23", 0); assert.equal(s2.cards[5].level, 4);
R.again(s2, 0, "2026-11-23", 0); assert.equal(s2.cards[5].level, 1, "从 15 天那级退两级");
// 90 天那级记得 → 毕业；毕业的不再排进队列
const s3 = R.create(); s3.cards[9] = { level: 5, due: "2026-11-23", reps: 6, lapses: 0, last: null };
R.plan(s3, [card(9, "2026-06-01")], "2026-11-23");
assert.equal(R.pass(s3, 0, "2026-11-23", 0).rating, "grad");
s3.today = null; assert.equal(R.plan(s3, [card(9, "2026-06-01")], "2026-11-24").length, 0);
// 从 v2 换过来
const m = R.migrate({ version: 2, plans: { 1: { stage: 2, regular: "2026-11-25", rescue: null } }, reviews: { 1: 2 } }, [card(1, "2026-11-18"), card(2, "2026-11-18")]);
assert.deepEqual([m.cards[1].level, m.cards[1].due, !!m.cards[2]], [2, "2026-11-25", false]);
console.log("PASS review v3: ladder, new limit, same-day relearn, lapse -2, graduate, migrate");
