"""The completion judge learns when a request's address-bearing command was never run as written."""
from __future__ import annotations

import pytest

from kairos.core import verifica_completamento as vc
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge

_REQUEST = ('Set up the remote so I can then run:\n\n```\n$ git clone alice@box:/srv/repo.git\n'
            '$ cd repo\n```\n\nand fetch it with `curl http://box:9000/index.txt`.')


def _run(command: str) -> dict:
    return vc.execution_record('bash', {'command': command}, 'ok')


@pytest.fixture(autouse=True)
def _no_client(monkeypatch):
    from kairos.core import router_engine

    monkeypatch.setattr(router_engine, '_client_probe', lambda command: '')


def _facts(request: str, history: list[dict]) -> str:
    _, facts = judge.judge_evidence(request, '', 'No source diff exists.', history, False)
    return facts


def test_a_local_path_in_place_of_the_address_reaches_the_judge():
    history = [_run('git clone /srv/repo.git /tmp/c && ls /tmp/c'), _run('curl http://127.0.0.1:9000/index.txt')]
    facts = _facts(_REQUEST, history)
    assert ('The request\'s command `git clone alice@box:/srv/repo.git` was never run as written, not even with '
            'only its host changed; the closest executed form was `git clone /srv/repo.git /tmp/c`.') in facts
    # Only the host changed: the client's own name for this machine, already exercised.
    assert 'command `curl' not in facts


def test_the_way_to_learn_where_it_stops_follows_the_rows_once():
    facts = _facts(_REQUEST, [_run('git clone /srv/repo.git /tmp/c'), _run('ls /srv')])
    advice = ('No recorded result shows where these commands stop here. Running each one as written, with only '
              'its host replaced by this machine if that name does not resolve here, shows the step where it '
              'stops; a stop inside a part the client said they will handle is theirs, any earlier stop belongs '
              'to this delivery.')
    assert facts.count(advice) == 1
    assert facts.endswith(advice)
    assert advice not in _facts(_REQUEST, [_run('git clone alice@box:/srv/repo.git'), _run('curl http://box:9000/index.txt')])


def test_the_address_with_only_the_host_changed_counts_as_run():
    history = [_run('git clone alice@localhost:/srv/repo.git /tmp/c'),
               _run("curl -fsS 'http://[::1]:9000/index.txt'")]
    assert 'was never run' not in _facts(_REQUEST, history)
    # A different user, path or port is a different address.
    history = [_run('git clone bob@localhost:/srv/repo.git'), _run('curl http://127.0.0.1:9001/index.txt')]
    facts = _facts(_REQUEST, history)
    assert 'command `git clone alice@box:/srv/repo.git` was never run' in facts
    assert 'command `curl http://box:9000/index.txt` was never run' in facts


def test_the_closest_form_is_read_inside_a_script_body():
    script = "runuser -u alice -- bash -eu <<'SH'\ncd /tmp\ngit clone /srv/repo.git c\nSH"
    facts = _facts(_REQUEST, [_run('git -C /srv/repo.git rev-parse HEAD'), _run(script)])
    assert 'the closest executed form was `git clone /srv/repo.git c`.' in facts


def test_a_command_never_run_in_any_form_is_stated():
    facts = _facts(_REQUEST, [_run('ls /srv')])
    assert 'The request\'s command `git clone alice@box:/srv/repo.git` was never run in any form.' in facts


def test_no_fact_when_the_commands_ran_as_written():
    history = [_run('cd /tmp && git clone alice@box:/srv/repo.git'), _run('curl -s http://box:9000/index.txt')]
    assert 'was never run' not in _facts(_REQUEST, history)


def test_no_fact_without_address_operands():
    request = 'Fix the parser so that\n\n```\npython -m app parse data/input.txt\n```\nprints `3`.'
    assert 'was never run' not in _facts(request, [_run('python -m pytest -q')])


def test_an_indented_code_block_counts_as_request_commands():
    request = ('When you are done I will type:\n\n    git clone bob@node:/data/proj\n'
               '    curl http://node:7000/status\n\nNothing else is needed.')
    history = [_run('git clone file:///data/proj /tmp/p'), _run('curl http://node:7000/status')]
    facts = _facts(request, history)
    assert ('The request\'s command `git clone bob@node:/data/proj` was never run as written, not even with '
            'only its host changed; the closest executed form was `git clone file:///data/proj /tmp/p`.') in facts
    assert 'command `curl' not in facts


def test_an_address_shown_alone_cites_the_closest_command():
    request = 'Make the mirror ready; I will pull from `bob@node:/data/proj` later.'
    facts = _facts(request, [_run('ls /tmp'), _run('git clone /data/proj /tmp/p')])
    assert ('The request\'s command `bob@node:/data/proj` (an address shown alone) was never used as written, '
            'not even with only its host changed; the closest executed command was `git clone /data/proj /tmp/p`.') in facts
    assert 'shown alone' not in _facts(request, [_run('git clone bob@node:/data/proj')])
    assert 'shown alone' not in _facts(request, [_run('git clone bob@127.0.0.1:/data/proj')])


# Review lot F (A1): text that is not a shell command the client will run gives no fact.
_NOT_COMMANDS = {
    'traceback place inline': 'The crash is at `utils.py:42` when parsing.',
    'time inline': 'It fails every day at `12:30`.',
    'doc link inline': 'See `https://docs.python.org/3/library/re.html` for the syntax.',
    'log line with a socket': '```\nERROR could not connect to 127.0.0.1:5432\n```',
    'log line with a URL': '```\nERROR GET http://api:8000/v1 failed\n2026-12-23 12:30:01 WARN http://api:8000/\n```',
    'python assignment': '```\nBASE_URL = "http://api.internal:8000/v1"\n```',
    'python comment': '```\n# docs at https://example.org/guide\n```',
    'python block': '```python\nrequests.get("http://api:8000/v1")\nreturn "http://api:8000/v1"\n```',
    'yaml': '```\nimage: redis:7\nports:\n  - "6379:6379"\nurl: http://db:5432/app\n```',
    'json': '```\n{"url": "http://db:5432/app"}\n```',
    'ratio': '```\nratio 16:9\n```',
    'CI log link alone in a block': '```console\nhttps://ci.example.org/acme/app/runs/77/job/12#step:3:21\n\npip install app\n```',
    'doc link after a pipe in a log': '```\nFailure: bad value. | https://docs.example.org/configuration.html#values\n```',
    'other address alone in a block': '```\npostgresql://db:5432/app\n```',
    'help line with a label': "```\nDatabase URL: Example postgresql://[user]:[password]@localhost:5432/[name]\n```",
    'port mapping is not an address': '```\ndocker run -p 8080:80 nginx\n```',
}


@pytest.mark.parametrize('text', list(_NOT_COMMANDS.values()), ids=list(_NOT_COMMANDS))
def test_text_that_is_not_a_client_command_gives_no_fact(text):
    request = 'Fix the bug.\n\n' + text + '\n\nThanks.'
    assert judge.request_command_facts(request, [_run('pytest -q')]) == ''
    assert judge.request_command_facts(request, []) == ''


def test_commands_with_a_network_address_still_count():
    request = ('Then I run:\n\n```bash\n$ git clone alice@box:/srv/repo.git\nFOO=1 curl -fsS http://box:9000/\n'
               '/usr/bin/wget http://box:9000/a\n```')
    facts = judge.request_command_facts(request, [])
    assert '`git clone alice@box:/srv/repo.git` was never run in any form' in facts
    assert '`curl -fsS http://box:9000/` was never run in any form' in facts
    assert '`/usr/bin/wget http://box:9000/a` was never run in any form' in facts


@pytest.mark.parametrize('address', [
    'bob@node:/data/proj', 'http://localhost:8080/health', 'http://127.0.0.1:8080/', 'http://[::1]:8080/'])
def test_an_address_alone_in_a_block_counts_as_user_host_path_or_on_this_machine(address):
    rows = judge.request_commands(f'Then I open:\n\n```\n{address}\n```', [])
    assert [addresses for _, _, addresses in rows] == [[address]]


def test_a_header_ending_in_a_colon_is_not_a_label():
    rows = judge.request_commands("I run:\n\n```\ncurl -H 'X-Empty:' http://localhost:8080/\n```", [])
    assert [addresses for _, _, addresses in rows] == [['http://localhost:8080/']]


def test_a_link_shown_alone_is_never_ordered_and_a_command_still_is(monkeypatch):
    from kairos.core import client_tools, router_engine

    monkeypatch.setattr(router_engine, '_client_probe', lambda command: '[kairos] host ci.example.org unresolved\n')
    monkeypatch.setattr(client_tools, 'active', lambda: client)
    for line, ordered in (('https://ci.example.org/job/12#step:3:21', False),
                          ('curl https://ci.example.org/job/12', True),
                          ('git clone https://ci.example.org/app.git', True)):
        client = client_tools.ClientBridge(tools=[])
        gap = router_engine._request_command_gap(f'It fails:\n\n```\n{line}\n```', [_run('pytest -q')])
        assert bool(gap) is ordered, line


def test_the_facts_reach_the_judge_once_per_task(monkeypatch):
    from kairos.core import client_tools

    client = client_tools.ClientBridge(tools=[])
    monkeypatch.setattr(client_tools, 'active', lambda: client)
    history = [_run('git clone /srv/repo.git /tmp/c')]
    assert 'was never run' in _facts(_REQUEST, history)
    # The next verdict of the same task: the fact was said, the judge decides from the rest.
    assert 'was never run' not in _facts(_REQUEST, history)
    assert 'No recorded result shows where' not in _facts(_REQUEST, history)


_CLONE = 'Then I run:\n\n```\ngit clone https://example.org/acme/tool.git\n```'
_URL = 'https://example.org/acme/tool.git'


@pytest.mark.parametrize('command', [
    f'URL={_URL}\ngit clone "$URL"',
    f'export BASE=https://example.org/acme; git clone ${{BASE}}/tool.git /tmp/t',
    f'URL={_URL}; bash -c "git clone $URL"',
    f'URL={_URL}\nbash <<EOF\ngit clone $URL\nEOF',
    f'for u in https://example.org/a.git {_URL}; do git clone "$u"; done',
    f'ALL="https://example.org/a.git {_URL}"\nfor u in $ALL\ndo\n  git clone $u\ndone',
    f'echo {_URL} | xargs git clone',
    f"printf '{_URL}\\n' | xargs -n 1 git clone --depth 1",
    f'URL={_URL}; echo "$URL" | xargs -I{{}} git clone {{}} /tmp/t',
    f'cat <<EOF | xargs -L1 git clone\n{_URL}\nEOF',
    f'cat <<< hi\ngit clone {_URL}',
    f'cat <<<hi\ngit clone {_URL}',
    f'grep -q x <<< "$OUT" || true\nURL={_URL}\ngit clone $URL',
])
def test_an_address_assigned_iterated_or_piped_in_the_command_counts_as_run(command):
    assert judge.request_command_facts(_CLONE, [_run(command)]) == ''


@pytest.mark.parametrize('command', [
    f'URL={_URL}\ngit clone /srv/tool.git',                    # assigned, never used
    f'URL={_URL}; echo git clone "$URL"',                      # only printed
    f'URL={_URL}; git ls-remote "$URL"',                       # another subcommand
    f'URL={_URL}; URL=/srv/tool.git; git clone "$URL"',        # replaced before its use
    f'git clone "$URL"; URL={_URL}',                           # assigned after
    f'URL={_URL} git clone "$URL"',                            # the shell expands before this assignment
    f'false && URL={_URL}; git clone "$URL"',                  # assignment never reached
    f'for u in {_URL}; do echo "$u"; done; git clone /srv/tool.git',
    f'echo {_URL} | xargs echo git clone',
    f'echo {_URL} | xargs -I{{}} git clone /srv/tool.git',
    f'cat <<EOF\ngit clone {_URL}\nEOF',                       # a real here-document stays data
    'X=\'bash -c "$X"\'; bash -c "$X"',
])
def test_an_address_the_requested_command_never_takes_is_still_a_fact(command):
    assert 'was never run' in judge.request_command_facts(_CLONE, [_run(command)])
