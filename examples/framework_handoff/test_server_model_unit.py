"""Server-model simulation and optional recorded-run validation without a server or GPU."""
import json
import os
from pathlib import Path
import pytest


def test_model_reproduces_saved_real_run():
    import server_model as model
    recorded = os.environ.get('KAIROS_FRAMEWORK_CAPTURE_DIR')
    if not recorded:
        pytest.skip('set KAIROS_FRAMEWORK_CAPTURE_DIR to a recorded replay directory')
    root = Path(recorded)
    assert root.is_dir(), 'the configured recorded replay directory must exist'
    capture = json.loads((root / 'requests.json').read_text())
    measured = json.loads((root / 'measurement.json').read_text())
    result = model.validate(capture, measured, model.PromptTokenizer())
    assert result['calls'] == 240
    assert result['prompt_matches'] == 240
    assert result['cache_matches'] >= 235
    # Inferred missing continuations are reported and never used by simulate.
    assert result['inferred_continuations'] == 35


def test_simulation_capacity_and_no_measured_input():
    import server_model as model
    tokenizer = model.PromptTokenizer()
    capture = json.loads((Path(__file__).parent / 'requests.json').read_text())
    one = model.simulate(capture, 1, tokenizer)
    eight = model.simulate(capture, 8, tokenizer)
    assert one['simulation'] and eight['simulation']
    # Unknown output also ends the reusable prefix at the prompt boundary.
    assert one['arms']['plain_bare']['recomputed_tokens'] == 1705
    assert one['arms']['openai_agents']['recomputed_tokens'] == one['arms']['openai_agents']['prompt_tokens']
    assert eight['arms']['openai_agents']['recomputed_tokens'] < one['arms']['openai_agents']['recomputed_tokens']
    assert eight['arms']['kairos']['recomputed_tokens'] == one['arms']['kairos']['recomputed_tokens']
    with pytest.raises(ValueError):
        model.simulate(capture, 0, tokenizer)


def test_simulation_interleaves_users_on_one_server():
    import server_model as model

    class Tokens:
        im_start, user = -2, -3
        seen = []

        def prompt(self, body):
            self.seen.append(body)
            return [body['user'] * 100 + index for index in range(20 * body['turn'])]
    calls = [{'user': user, 'turn': turn, 'role': 'writer', 'body': {'user': user, 'turn': turn}}
             for user in (1, 2) for turn in (1, 2)]
    capture = {'users': 2, 'arms': {'kairos': calls}}
    tokens = Tokens()
    one = model.simulate(capture, 1, tokens)
    assert [(body['turn'], body['user']) for body in tokens.seen] == [(1, 1), (1, 2), (2, 1), (2, 2)]
    # One copy: the other user has taken the place. Two copies: turn 2 finds turn 1 up to its bookmark (20 - 4).
    assert one['users'] == 2 and one['arms']['kairos']['recomputed_by_user'] == {1: 60, 2: 60}
    two = model.simulate(capture, 2, tokens)
    assert two['arms']['kairos']['recomputed_by_user'] == {1: 44, 2: 44}
    assert two['arms']['kairos']['ratio_recomputed_over_kairos'] == 1


def measured_run(variable):
    """Le regressioni su misure esterne richiedono un percorso esplicito."""
    if not (folder := os.environ.get(variable)):
        pytest.skip(f'{variable} not set: external measured run unavailable')
    root = Path(folder)
    assert root.is_dir(), f'{variable} must name a measured-run directory'
    return root


def test_byte_limited_cache_reproduces_the_run_where_the_server_evicted():
    import server_model as model
    root = measured_run('KAIROS_HANDOFF_M281')
    capture = json.loads((root / 'requests-native-10.json').read_text())
    measured = json.loads((root / 'measurement-native-10.json').read_text())
    tokenizer = model.PromptTokenizer()
    # AutoGen loses its copies from turn 7: too many checkpoints for 8192 MiB, the default of --cache-ram.
    real = model.validate(capture, measured, tokenizer, model.ByteServer(tokenizer))
    assert real['calls'] == real['prompt_matches'] == 280
    assert real['cache_matches'] >= 270
    larger = model.validate(capture, measured, tokenizer, model.ByteServer(tokenizer, 32768))
    assert larger['cache_matches'] < real['cache_matches']


def test_a_tool_result_is_not_a_user_message():
    import server_model as model

    class Tokens:
        im_start, user, tool_response = -2, -3, -4
    prompt = [1] * 50 + [-2, -3, 9, -4] + [1] * 50 + [-2, -3, 9, 1] + [1] * 5000
    server = model.ByteServer(Tokens)
    server.call(prompt)
    assert 104 in server.ck and 50 not in server.ck
