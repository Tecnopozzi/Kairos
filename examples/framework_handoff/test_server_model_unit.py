"""Modello contro la corsa vera, senza server o GPU."""
import json
from pathlib import Path
import pytest


def test_model_reproduces_saved_real_run():
    import server_model as model
    root = Path('/home/luca/jarvis/Kairos/materiale/claude2_2312/m248_5060/20261227T113626')
    assert root.is_dir(), 'serve la corsa reale M248 per questa regressione'
    capture = json.loads((root / 'requests.json').read_text())
    measured = json.loads((root / 'measurement.json').read_text())
    result = model.validate(capture, measured, model.PromptTokenizer())
    assert result['calls'] == 240
    assert result['prompt_matches'] == 240
    assert result['cache_matches'] >= 235
    # La ricostruzione delle continuazioni mancanti è dichiarata, mai usata da simulate.
    assert result['inferred_continuations'] == 35


def test_simulation_capacity_and_no_measured_input():
    import server_model as model
    tokenizer = model.PromptTokenizer()
    capture = json.loads((Path(__file__).parent / 'requests.json').read_text())
    one = model.simulate(capture, 1, tokenizer)
    eight = model.simulate(capture, 8, tokenizer)
    assert one['simulation'] and eight['simulation']
    # M250: anche output non noto interrompe il prefisso al confine del prompt.
    assert one['arms']['plain_bare']['recomputed_tokens'] == 1705
    assert one['arms']['openai_agents']['recomputed_tokens'] == one['arms']['openai_agents']['prompt_tokens']
    assert eight['arms']['openai_agents']['recomputed_tokens'] < one['arms']['openai_agents']['recomputed_tokens']
    assert eight['arms']['kairos']['recomputed_tokens'] == one['arms']['kairos']['recomputed_tokens']
    with pytest.raises(ValueError):
        model.simulate(capture, 0, tokenizer)
