import json

import pytest

from backend.services.tutor_reply_parser import TutorReplyParser


@pytest.mark.parametrize('wrapper', ['{}', '```json\n{}\n```', '  \n```JSON\n{}\n```\n ', '```\n{}\n```'])
def test_structured_question_is_preserved(wrapper):
    reply = {
        'content': 'Try this question.',
        'questions': [],
        'teacher_question_ids': [],
    }
    assert TutorReplyParser().parse(wrapper.format(json.dumps(reply))) == reply


@pytest.mark.parametrize('answer', [
    'ok',
    'Here is an explanation.\n\nSee `src/main.py`.',
    '## Example\n\n```python\nprint("hello")\n```',
])
def test_plain_answers_preserve_markdown(answer):
    assert TutorReplyParser().parse(answer) == {
        'content': answer,
        'questions': [],
        'teacher_question_ids': [],
    }


@pytest.mark.parametrize('answer', [
    '', '   ', None,
    '{"content": "unfinished',
    '```json\n{"content": "unfinished\n```',
    '[{"content":"unexpected array"}]',
    '<tool_call>{"name":"read_file"}</tool_call>',
    '{"content":"<tool_call>read_file</tool_call>"}',
])
def test_empty_malformed_structured_and_unexecuted_tool_answers_are_rejected(answer):
    with pytest.raises(ValueError):
        TutorReplyParser().parse(answer)
