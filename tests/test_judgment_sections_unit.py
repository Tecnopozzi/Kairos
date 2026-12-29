"""Measured sections preserve the client wrapper byte for byte."""
from __future__ import annotations

import pytest

from test_judgment_client_steps_unit import start
from client_shell import SH, run_sh
from kairos.core import client_tools

pytestmark = pytest.mark.skipif(SH is None, reason='the probes require POSIX sh')


@pytest.mark.parametrize('header,trailer', [
    ('<returncode>0</returncode>\n<output>\n', '</output>'),
    ('<output>', '</output>\n(Current directory: /client)'),
    ('', '(Current directory: /client)'),
])
def test_sections_preserve_the_same_client_wrapper_as_separate_probes(header, trailer):
    probes = {'scan': "printf 'completion-location-facts: []\\n'",
              'delivery': "printf 'diff --git a/mod.py b/mod.py\\n+value = 2\\n'"}
    merged = run_sh(client_tools.with_sections(probes), capture_output=True, text=True)
    output, _ = client_tools._read_diff_stat(header + merged.stdout + trailer)
    sections = client_tools.read_sections(output)
    for label, probe in probes.items():
        alone = run_sh(probe, capture_output=True, text=True)
        assert sections[label] == header + alone.stdout + trailer


def test_judge_gets_identical_wrapped_delivery_from_a_merged_command(start):
    from test_judgment_client_steps_unit import _judgment
    from kairos.core import verifica_completamento as vc

    header, trailer = '<returncode>0</returncode>\n<output>\n', '</output>'
    client = start(clip=lambda output: header + output + trailer)
    _judgment()
    client.bridge.call('bash', {'command': 'python3 helper.py'})
    seen = _judgment('Check third.py again.')
    assert 'engine-section' in client.calls[-1]
    alone = run_sh(vc.DELIVERY_DIFF_PROBE, cwd=client.repo, env=client.env, capture_output=True, text=True)
    assert seen['diff'] == header + alone.stdout + trailer


def test_missing_scan_is_discarded_even_if_windows_is_detected_during_the_call(start, monkeypatch):
    from kairos import config
    from kairos.core import verifica_completamento as vc
    from test_judgment_client_steps_unit import _judgment

    monkeypatch.setattr(config, 'OPENAI_CLIENT_COMMAND_LIMIT', -1)

    def clip(output: str) -> str:
        # The lost head leaves the scanner tail before the intact sections.
        if 'engine-section scan' in output:
            return output[output.index('completion-location-facts:'):] + '\nplatform win32 -- Python 3.12\n'
        return output

    client = start(clip=clip)
    vc.delivery_diff()
    (client.repo / 'mod.py').write_text('# C:\\Users\\me\\x\nvalue = 2\n')
    client.bridge.completion_state.pop('diff_probe_cache', None)
    seen = _judgment()
    assert client.bridge.windows_client
    alone = run_sh(vc.DELIVERY_DIFF_PROBE, cwd=client.repo, env=client.env, capture_output=True, text=True)
    assert seen['diff'] == alone.stdout
    assert 'completion-location-facts:' not in seen['diff']
    assert vc.delivery_diff()[0] == alone.stdout
