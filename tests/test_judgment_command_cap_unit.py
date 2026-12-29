"""The merged command respects the Windows ceiling even after installation."""
from __future__ import annotations

import pytest
import test_judgment_client_steps_unit as steps
from test_judgment_client_steps_unit import start, pytestmark
from kairos import config
from kairos.extensions.daimones.core.ciclope import completion_locations as cl


@pytest.mark.parametrize('known_windows', [True, False])
def test_merged_judgment_survives_windows_command_cap(start, monkeypatch, known_windows):
    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)
    real_run = steps.run_sh

    def capped(command, **kwargs):
        return real_run(command[:8191], **kwargs)

    monkeypatch.setattr(steps, 'run_sh', capped)
    client = start()
    client.bridge.windows_client = known_windows
    seen = steps._judgment()
    assert seen['diff'] and 'helper.py' in seen['facts']
    assert client.bridge.windows_client
    oversized = [c for c in client.calls if len(c) > cl.CLIENT_COMMAND_LIMIT]
    assert len(oversized) == (0 if known_windows else 1)
    client.bridge.call('bash', {'command': 'python3 helper.py'})
    begin = len(client.calls)
    seen = steps._judgment('Look at third.py again.')
    assert seen['diff'] and 'helper.py' in seen['facts']
    assert len(client.calls[begin:]) == 1
    assert 'engine-section' in client.calls[-1]
    assert len(client.calls[-1]) <= cl.CLIENT_COMMAND_LIMIT


def test_a_missing_section_header_cannot_become_the_diff_wrapper(start):
    def clip(output):
        if 'engine-section' not in output:
            return output
        # The head is lost inside scan; its tail and the other sections remain.
        return output[output.index('completion-location-facts:'):]

    client = start(clip=clip)
    steps._judgment()
    # Reenable the merged command to isolate delivery clipping without the initial cache.
    client.bridge.completion_state.pop('judgment_output_clipped', None)
    client.bridge.call('bash', {'command': 'python3 helper.py'})
    seen = steps._judgment('Measure the wrapped diff.')
    alone = steps.run_sh(steps.vc.DELIVERY_DIFF_PROBE, cwd=client.repo, env=client.env,
                         capture_output=True, text=True)
    assert seen['diff'] == alone.stdout
    assert client.bridge.completion_state.get('judgment_output_clipped') is True
