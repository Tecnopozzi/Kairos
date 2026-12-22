"""Which list items of a request become requirements the completion gate asks citations for."""
from __future__ import annotations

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
