"""Validate daytime answer excerpts and render an experimental GAP report."""
from pathlib import Path
import re


def resolve_answers(refs, messages_by_id, normalize_id):
    answers = []
    rejected = 0
    if not isinstance(refs, list):
        return answers, 1
    for ref in refs:
        if not isinstance(ref, dict):
            rejected += 1
            continue
        mid = normalize_id(ref.get('message_id'))
        msg = messages_by_id.get(mid)
        quote = ref.get('quote')
        if not msg or msg['role'] != 'assistant' or not isinstance(quote, str) or not quote.strip():
            rejected += 1
            continue
        body = msg['text']
        quote = quote.strip()
        start = body.find(quote)
        if start == -1:
            # A model may wrap lines differently. Recover the original text from the source.
            parts = re.split(r'\s+', quote)
            match = re.search(r'\s+'.join(map(re.escape, parts)), body)
            if match is None:
                rejected += 1
                continue
            start, end = match.span()
        else:
            end = start + len(quote)
        # Use the source paragraphs containing the quotation so a partial quote
        # cannot leave the user with a dangling sentence.
        previous = body.rfind('\n\n', 0, start)
        following = body.find('\n\n', end)
        excerpt = body[0 if previous < 0 else previous + 2:len(body) if following < 0 else following].strip()
        answer = {'message_id': mid, 'text': excerpt}
        if answer not in answers:
            answers.append(answer)
    return answers, rejected


def render_report(path, report):
    s = report['summary']
    lines = [f'# {report["day"]} GAP · 白天答案版', '',
             f'共 {s["messages"]} 条对话消息，含 {s["images_sent"]} 张原图。'
             f' {report["model"]}，思考预算 {s["thinking_budget"]}，耗时 {s["seconds"]:.2f} 秒。', '',
             f'学习点 {s["count"]} 条，其中有白天答案 {s["with_daytime_answer"]} 条，答案留空 {s["without_daytime_answer"]} 条。'
             f' 待确认 {s["unresolved"]} 条。', '',
             f'用户消息状态覆盖 {s["checked_count"]}/{s["user_messages"]}。'
             f' 决定与记录不一致 {len(s["decision_mismatches"])} 条，未通过原文校验的引用 {s["rejected_answer_refs"]} 处。', '',
             '正文逐段取自指定的白天助手原文。原文匹配与语义是否对题是两项核验。', '']
    if s['missing_sections'] or s['invalid'] or s['decision_mismatches'] or s['image_checks_missing']:
        lines.extend(['输出检查发现缺项，详细数据见同目录的服务器 JSON。', ''])
    for index, gap in enumerate(report['gaps'], 1):
        sources = gap.get('source_locations')
        location = '、'.join(
            f'会话 {item["conversation_id"]} / 消息 {item["message_id"]}'
            if item['conversation_id'] is not None else f'消息 {item["message_id"]}'
            for item in sources
        ) if sources else '消息 ' + '、'.join(map(str, gap['evidence_ids']))
        lines += [f'## {index}. {" ".join(gap["title"].split())}', '',
                  f'**类型**　{gap["category"]} → {gap["subtype"]}', '',
                  f'**原对话**　{location}', '']
        if not gap['content']:
            lines += ['**内容**　暂无已核对的白天答案。', '']
        for answer in gap['content']:
            lines += [f'**内容**　助手消息 {answer["message_id"]}', '',
                      *(f'> {line}' if line else '>' for line in answer['text'].splitlines()), '']
    if report['unresolved']:
        lines += ['## 学习点尚待确认', '']
        for item in report['unresolved']:
            lines.append(f'- 用户消息 {item["message_id"]} — {item.get("why", "")}')
    Path(path).write_text('\n'.join(lines) + '\n', encoding='utf-8')
