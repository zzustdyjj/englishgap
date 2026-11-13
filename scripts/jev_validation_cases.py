"""Predeclared synthetic validation cases; not human labels or real voice data.

Keep prefixes/completions in this same split. Do not tune on observed results.
Tuple contract matches benchmark_jev_live.CASES.
"""
VALIDATION_CASES = [
    ('val_reason_open', 'reason', 'Why did you miss the bus?', ['I missed it because my'], 'wait', False),
    ('val_reason_done', 'reason', 'Why did you miss the bus?', ['I missed it because my alarm did not ring.'], 'reply', False),
    ('val_object_open', 'complement', 'What did the teacher ask you to do?', ['She asked me to put the'], 'wait', False),
    ('val_object_done', 'complement', 'What did the teacher ask you to do?', ['She asked me to put the books on the desk.'], 'reply', False),
    ('val_repair_open', 'repair', 'When is the meeting?', ['It starts on Tuesday, sorry, I meant'], 'wait', False),
    ('val_repair_done', 'repair', 'When is the meeting?', ['It starts on Tuesday, sorry, I meant', 'Thursday afternoon.'], 'reply', False),
    ('val_if_open', 'condition', 'What will you do tomorrow?', ['如果明天不下雨的话，我就'], 'wait', False),
    ('val_if_done', 'condition', 'What will you do tomorrow?', ['如果明天不下雨的话，我就去爬山。'], 'reply', False),
    ('val_control_hold', 'control', 'Shall I explain the answer?', ['不要提示，我还想自己试试。'], 'wait', False),
    ('val_control_release', 'control', 'I will give you time.', ['不要提示，我还想自己试试。', '想不出来，帮我解释一下吧。'], 'reply', True),
    ('val_quote_control', 'quote', 'Which sentence is confusing?', ['Explain "Do not answer until I finish", please.'], 'reply', False),
    ('val_negative_control', 'control', 'Would you like me to explain?', ['Not yet, give me a moment.'], 'wait', False),
    ('val_hint', 'help', 'Describe what you bought.', ['我想说它很划算，可是不知道划算怎么说，你提示我一下。'], 'reply', False),
    ('val_searching', 'hesitation', 'Describe what you bought.', ['It was, uh, how can I, let me find the word'], 'wait', False),
    ('val_ack_answer', 'short', '要我现在举个例子吗？', ['好啊。'], 'reply', False),
    ('val_place_answer', 'short', 'Where did you leave your keys?', ['In my jacket.'], 'reply', False),
    ('val_mixed_open', 'mixed', 'Tell me about your train trip.', ['我本来想说 The train was delayed due to'], 'wait', False),
    ('val_mixed_done', 'mixed', 'Tell me about your train trip.', ['The train was delayed due to', '大雪，heavy snow.'], 'reply', False),
    ('val_period_open', 'punctuation', 'What did you notice?', ['I noticed that the.'], 'wait', False),
    ('val_period_done', 'punctuation', 'What did you notice?', ['I noticed that the.', 'door was open.'], 'reply', False),
    ('val_list_open', 'list', 'What should we buy?', ['We need milk, rice, and also some'], 'wait', False),
    ('val_list_done', 'list', 'What should we buy?', ['We need milk, rice, and also some', 'apples. That is everything.'], 'reply', False),
    ('val_abandon', 'topic', 'What happened at the airport?', ['When we arrived at', 'Never mind that story. What does luggage mean?'], 'reply', False),
    ('val_bad_grammar', 'grammar', 'What happened to your phone?', ['Yesterday my phone fall in water and now it no work.'], 'reply', False),
    ('val_hold_complete', 'hold', 'Tell me what you think.', ['I disagree with that idea. There is more, do not jump in yet.'], 'wait', False),
    ('val_hold_persists', 'hold', 'Take your time, I will wait.', ['Maybe the second one, um, still thinking.'], 'wait', True),
    ('val_ambiguous_tail', 'ambiguous', 'What happened at dinner?', ['Well, that was unexpected...'], 'ambiguous', False),
    ('val_ambiguous_ack', 'ambiguous', 'Tell me about your weekend.', ['哦。'], 'ambiguous', False),
]
