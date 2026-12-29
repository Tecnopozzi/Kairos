"""A failed scan is not repeated without a new client step."""
from __future__ import annotations

from test_judgment_client_steps_unit import start, pytestmark
from kairos.extensions.daimones.core.ciclope import completion_locations as cl
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge
from kairos.core import verifica_completamento as vc


def test_failed_location_scan_is_reused_until_a_worker_step(start, monkeypatch):
    monkeypatch.setattr(cl, 'CLIENT_PYTHON', 'false')  # The client has no Python.
    client = start()
    unavailable = cl.review_locations({'storia_chiamate': []})
    assert 'unavailable' in unavailable['location_measurement']
    sent = len(client.calls)
    # Ciclope, router and judge read the same failed scan.
    assert judge.measure_locations([]) == []
    assert judge.measure_locations([]) == []
    assert cl.review_locations({'storia_chiamate': [], 'verdetti_ciclope': [
        {'reason': 'Another location: helper.py.'}]}) == unavailable
    assert len(client.calls) == sent
    client.bridge.call('bash', {'command': 'cat helper.py'})
    cl.review_locations({'storia_chiamate': []})
    assert len(client.calls) > sent + 1


def test_failed_scan_remembers_leaving_the_repository(start, monkeypatch, tmp_path):
    monkeypatch.setattr(cl, 'CLIENT_PYTHON', 'false')
    client = start()
    cl.review_locations({'storia_chiamate': []})
    plain = tmp_path / 'plain'
    plain.mkdir()
    client.repo = plain
    client.bridge.call('bash', {'command': 'cd ../plain'})
    assert 'no git repository' in cl.review_locations({})['location_measurement']
    client.bridge.call('bash', {'command': 'cd ../plain'})
    begin = len(client.calls)
    assert 'no git repository' in cl.review_locations({})['location_measurement']
    assert max(map(len, client.calls[begin:])) < 3000
    assert client.bridge.completion_state['location_repository'] is False


def test_a_successful_scan_replaces_an_earlier_failure_on_the_same_tree(start, monkeypatch):
    python = cl.CLIENT_PYTHON
    monkeypatch.setattr(cl, 'CLIENT_PYTHON', 'false')
    client = start()
    assert 'unavailable' in cl.review_locations({})['location_measurement']
    monkeypatch.setattr(cl, 'CLIENT_PYTHON', python)
    client.bridge.call('bash', {'command': 'cat helper.py'})
    recovered = cl.review_locations({})
    assert recovered['location_facts']
    sent = len(client.calls)
    again = cl.review_locations({})
    assert again['location_facts'] == recovered['location_facts']
    assert 'reused' in again['location_measurement']
    assert len(client.calls) == sent


def test_failed_scan_expires_after_a_worker_step_even_if_another_probe_restores_the_fingerprint(start, monkeypatch):
    python = cl.CLIENT_PYTHON
    monkeypatch.setattr(cl, 'CLIENT_PYTHON', 'false')
    client = start()
    assert 'unavailable' in cl.review_locations({})['location_measurement']
    fingerprint = client.bridge.completion_state['diff_probe_fingerprint']
    # A second transient error must also be recoverable on the next step.
    for available in (False, True):
        client.bridge.call('bash', {'command': 'cat helper.py'})
        vc._no_source_changed(vc.execution_record('bash', {'command': 'pytest tests'}, 'F'), [])
        assert client.bridge.completion_state['diff_probe_fingerprint'] == fingerprint
        if available:
            monkeypatch.setattr(cl, 'CLIENT_PYTHON', python)
        before = len(client.calls)
        result = cl.review_locations({})
        assert len(client.calls) > before
        assert bool(result['location_facts']) is available
        sent = len(client.calls)
        cl.review_locations({})
        assert len(client.calls) == sent
