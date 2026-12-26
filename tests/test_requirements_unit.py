"""Which list items of a request become requirements the completion gate asks citations for."""
from __future__ import annotations

import pytest

from kairos.core import verifica_completamento as vc


def _request(user: str, instructions: str = '') -> str:
    if not instructions:
        return user
    return f'<client_instructions>\n{instructions}\n</client_instructions>\n\n{user}'


def test_client_instructions_are_not_requirements():
    instructions = '1. Edit the source code of the repo to resolve the issue\n2. Rerun your reproduce script\n'
    user = 'The parser crashes.\n\n- Make `parse()` return None on empty input\n'
    assert vc.enumerated_requirements(_request(user, instructions)) == ['Make `parse()` return None on empty input']


def test_environment_label_value_entries_are_not_requirements():
    user = ('Saving fails.\n\n### Environment\n- OS: Debian\n- Runtime version:  2.7.1\n'
            '- Tool version: latest main (any build)\n- Browser:\n\n### Expected\n- Saving keeps the file mode\n'
            '- Default timeout: must be 30 seconds\n')
    assert vc.enumerated_requirements(user) == ['Saving keeps the file mode', 'Default timeout: must be 30 seconds']


def test_request_for_material_answered_by_the_following_block_is_not_a_requirement():
    user = ('## Meta\n+ Include output of `tool --info`.\n\n```\n$ tool --info\nversion 1.2\n```\n'
            '+ Support a `--quiet` flag\n')
    assert vc.enumerated_requirements(user) == ['Support a `--quiet` flag']


def test_instruction_followed_by_code_example_stays_a_requirement():
    user = ('- [ ] Update `build()` to convert the key\n```python\ndef build(self):\n    ...\n```\n'
            '- [ ] Add a unit test for the change\n')
    assert vc.enumerated_requirements(user) == ['Update `build()` to convert the key', 'Add a unit test for the change']


def test_unanswered_request_for_material_stays_a_requirement():
    assert vc.enumerated_requirements('- Include output of `tool --info` in the report\n') == [
        'Include output of `tool --info` in the report']


_DONE = 'OUTCOME: DONE\nSIGNAL: tests pass\nHYPOTHESIS: none\nDEDALO_TASK: none'
_HISTORY = [{'strumento': 'bash', 'args': {'command': 'pytest -q'}, 'esito': '3 passed'}]
_ISSUE_FORM = (
    'Add a `margin` option to the catalog loader.\n\n**Before submitting**\nPlease check the following:\n\n'
    '- [x] I have described the purpose of the suggested change, specifying what I need the enhancement to '
    'accomplish, i.e. what problem it solves.\n'
    '- [x] I have included any relevant links, screenshots, environment information, and data relevant to '
    'implementing the requested feature, as well as pseudocode for how I want to access the new functionality.\n'
    '- [x] If I have ideas for how the new feature could be implemented, I have provided explanations and/or '
    'pseudocode and/or task lists for the steps.\n')


def test_issue_form_statements_never_reach_the_judge_or_block_done():
    assert 'Enumerated requirements' not in vc.requirement_review(_ISSUE_FORM, _HISTORY, '')
    assert vc.citation_gap(_ISSUE_FORM, _DONE, _HISTORY, '') == ''


@pytest.mark.parametrize('item', [
    "I've explained how the output should look",
    'Yes, we have already written down why we need this option',
    'I described what I want the command to print',
    'I have searched for open bugs like this one',
    'I have searched existing issues',
    'I have explained how I want and need the loader to behave',
])
def test_a_wish_inside_the_report_of_a_past_act_is_not_a_requirement(item):
    assert vc.enumerated_requirements(f'- [x] {item}\n') == []


@pytest.mark.parametrize('item', [
    'Add an unit test for changes',
    'I need `parse()` to raise ValueError on empty input',
    'I need what `parse()` returns to be a list',
    'I have read the docs and I want this behaviour changed',
    "I have read the docs and I'd really like this behaviour changed",
    'I have described how the parser fails, but it should return None',
    'I have described how it fails and `parse()` should return None',
    'I noticed how slow `load()` is and want it cached',
    'I found why it fails - `load()` must close the file',
    'I found why it fails – `load()` must close the file',
    'I found why it fails (`load()` must close the file)',
    'I noticed what the docs say but they should mention `margin`',
    'I wonder whether the loader should cache its results',
    'I have described how the parser fails and it should return None',
    'I have noticed that the parser should reject empty input',
    'I have a file which must be parsed as UTF-8',
    'I have nested lists where empty rows should be dropped',
    'We would like the loader to show how many rows it read',
])
def test_a_wish_that_holds_the_sentence_stays_a_requirement(item):
    request = f'- [ ] {item}\n'
    assert vc.enumerated_requirements(request) == [item]
    assert item in vc.citation_gap(request, _DONE, _HISTORY, '')
