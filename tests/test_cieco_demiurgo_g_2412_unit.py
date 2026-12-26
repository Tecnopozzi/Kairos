"""Blind reproduction tests for three engine defects (24/12), written from the case description only.

1. a valid plan block from the Demiurge is an answer: it is kept, not asked again nor replaced;
2. a Dedalo refusal names tool arguments as the tool schema offered to the model names them;
3. a requested ``git clone URL`` counts as run when a variable, a loop or xargs supplied the URL, and
   a here-string on an earlier line does not hide the commands after it.
"""
from __future__ import annotations

import ast
import inspect
import re
import subprocess
from pathlib import Path

import pytest

from kairos import config
from kairos.core import ciclo, client_tools, guardia_uscita, router_engine
from kairos.core import verifica_completamento as vc
from kairos.core.schemas import UserContext
from kairos.extensions.daimones.core.dedalo import dedalo as dedalo_module
from kairos.extensions.daimones.core.demiurgo import demiurgo_giudice as judge


# --- 1. a valid plan is accepted ---------------------------------------------------------------------

STEP = 'write the parser module'
PLAN = f"""{ciclo.MARCATORE_PIANO}
GOAL: the command line tool reads the file and prints the totals.
1. {STEP} | dedalo | done when: the parser reads the sample file
2. print the totals | dedalo | done when: the totals match the sample
{ciclo.RIGA_DESTINATARIO} me"""


@pytest.fixture()
def daimones(monkeypatch):
    from kairos.core import registries
    from kairos.core.schemas import Capability, DaimonSpec, Result

    saved = registries._capture_state()
    registries._reset_all()
    registries.register_daimon(DaimonSpec(
        name='dedalo', nickname='Dedalo', description='Writes code and files.', match_patterns=(r'code',),
        tools=('execute_task',), system_prompt='HAT-DEDALO',
        handle=lambda task, _ctx: Result(task.id, 'ok', 'done'),
        capabilities=(Capability('execute_task', 'Writes files.', {'name': 'str'}),)))
    registries.register_daimon(DaimonSpec(
        name='demiurgo', nickname='the Demiurge', description='Plans technical work.', match_patterns=(),
        tools=(), system_prompt='HAT-DEMIURGO', handle=lambda task, _ctx: Result(task.id, 'ok', 'done')))
    yield
    monkeypatch.undo()
    registries._restore_state(saved)


@pytest.mark.parametrize('reply', [PLAN, 'The work is big, so I leave a plan first.\n\n' + PLAN],
                         ids=['plan-only', 'prose-then-plan'])
@pytest.mark.parametrize('caged', [True, False], ids=['caged', 'client'])
def test_a_valid_plan_is_accepted_and_reaches_the_next_step(monkeypatch, daimones, reply, caged):
    assert ciclo.passi(ciclo.leggi_piano(reply), ('dedalo', 'demiurgo')), 'premise: the engine can read the plan'
    for key in ('DEMIURGO_SCRIVE_PROMPT', 'DEDALO_PRIMA_STESURA', 'DEDALO_FRESCO_PRIMA'):
        monkeypatch.setattr(config, key, False, raising=False)
    monkeypatch.setattr(client_tools, 'active', lambda: None)
    monkeypatch.setattr(client_tools, 'protected', lambda: caged)
    calls: list[tuple[str, str]] = []

    def execute(system: str, task: str, phase: str) -> str:
        calls.append((phase, system + '\n' + task))
        assert len(calls) < 40, [name for name, _ in calls]
        if phase == 'orientamento':
            return 'HANDOFF demiurgo: plan the command line tool'
        if phase == 'C:demiurgo':
            # A judgment of work already done is not the planning answer under test.
            return 'OUTCOME: DONE\nREASON: checked' if any(p == 'C:dedalo' for p, _ in calls) else reply
        if phase == 'C:dedalo':
            guardia_uscita.registra_run('dedalo', 'ok', [{
                'nome': 'execute_task', 'argomenti': {'name': 'tool', 'file': 'parser.py', 'content': 'x = 1'},
                'risultato': 'files written: parser.py'}])
            return 'SUMMARY: the step is finished.'
        return 'The tool is ready.'

    router_engine.esegui_turno(
        guscio_a='A', contesto='B', coda_volatile='NOW', richiesta='Build a command line tool for my totals.',
        prompt_empatico='D', sovracontesto='', cappello_c='C', cappello_d='D', esecutore=execute,
        daimon_disponibili={'dedalo': 'HAT-DEDALO', 'demiurgo': 'HAT-DEMIURGO'}, daimon_eredita_ab=True,
        giudica_ciclo=lambda *_a, **_k: ciclo.Verdetto(ciclo.AVANZA, 'the step moved on'))

    phases = [phase for phase, _ in calls]
    assert 'C:demiurgo' in phases, 'premise: the planner was asked'
    after_plan = phases[phases.index('C:demiurgo') + 1:]
    assert after_plan and after_plan[0] != 'C:demiurgo', f'a valid plan is not asked again: {phases}'
    following = calls[phases.index('C:demiurgo') + 1][1]
    assert STEP in following and 'the parser reads the sample file' in following, following
    assert router_engine._MOTIVO_VERDETTO_MANCANTE not in '\n'.join(text for _, text in calls)
    if caged:  # the client path has no cycle judge: there the engine does not walk a plan without HANDOFF
        assert after_plan[0] == 'C:dedalo', f'the plan goes to its first executor: {phases}'


# --- 2. refusals speak the tool schema ---------------------------------------------------------------

SOURCE = 'def first(x):\n    return x\n\n\ndef second(x):\n    return x\n'
LONG_SOURCE = ''.join(f'value_{i} = {i}\n' for i in range(60))


def _tools() -> dict:
    return {tool.__name__: tool for tool in dedalo_module._tools(UserContext(user_id='dedalo'))}


def _public(tool) -> set[str]:
    return set(inspect.signature(tool).parameters)


def _internal(tool) -> set[str]:
    """Python parameter names the schema of this tool hides behind another name."""
    original = getattr(tool, '__wrapped__', None)
    return set(inspect.signature(original).parameters) - _public(tool) if original else set()


def _wrong_names(text: str, tools: dict, own: set[str]) -> set[str]:
    """Argument names in the text that no schema offers: hidden names, or keywords a named tool lacks."""
    hidden = own | {name for tool_name, tool in tools.items()
                    if re.search(rf'\b{tool_name}\b', text) for name in _internal(tool)}
    wrong = {name for name in hidden if re.search(rf'\b{name}\b', text)}
    for tool_name, arguments in re.findall(r'\b(\w+)\(([^()]*)', text):
        if tool_name in tools:
            wrong |= set(re.findall(r'\b(\w+)\s*=', arguments)) - _public(tools[tool_name])
    return wrong


@pytest.fixture()
def project(tmp_path, monkeypatch) -> Path:
    path = tmp_path / 'cage' / 'demo'
    path.mkdir(parents=True)
    for name, content in {'one.py': SOURCE, 'two.py': SOURCE, 'long.py': LONG_SOURCE}.items():
        (path / name).write_text(content, encoding='utf-8')
    for args in (['init', '-q'], ['add', '-A'],
                 ['-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'base']):
        subprocess.run(['git', *args], cwd=path, check=True)
    monkeypatch.delenv('KAIROS_DEDALO_DESTINAZIONE', raising=False)
    monkeypatch.setattr(dedalo_module, 'DEDALO_ROOT', path.parent)
    guardia_uscita.inizia('Fix the program')
    return path


@pytest.mark.parametrize('call', [
    {'name': 'zzqqxx', 'file': 'a.py', 'content': 'x = 1\n'},
    {'name': 'demo', 'search': 'return x', 'content': 'return 2'},
    {'name': 'demo', 'file': 'absent.py', 'search': 'return x', 'content': 'return 2'},
    {'name': 'demo', 'file': 'one.py', 'search': 'return x', 'content': 'return 2'},
    {'name': 'demo', 'file': 'long.py', 'content': 'value_0 = 0\n'},
    {'name': 'demo', 'file': 'one.py', 'content': 'def first(x):\n    y = x\n    z = y\n    return z\n'},
], ids=['unknown-project', 'search-in-many-files', 'search-in-absent-file', 'search-not-unique',
        'whole-file-shrinks', 'whole-file-drops-definitions'])
def test_a_refused_write_names_the_schema_arguments(project, call):
    tools = _tools()
    before = {path.name: path.read_bytes() for path in project.glob('*.py')}
    answer = tools['execute_task'](**call)
    assert {path.name: path.read_bytes() for path in project.glob('*.py')} == before, 'premise: refused'
    assert _wrong_names(answer, tools, _internal(tools['execute_task'])) == set(), answer


def _returned_texts() -> list[tuple[int, str, set[str], str]]:
    """(line, function, its parameters, text) of every message a function of the Dedalo module returns."""
    tree = ast.parse(Path(dedalo_module.__file__).read_text(encoding='utf-8'))
    found: list[tuple[int, str, set[str], str]] = []

    def text_of(node: ast.AST) -> str:
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, str) else ''
        if isinstance(node, ast.JoinedStr):
            return ''.join(part.value if isinstance(part, ast.Constant) else '{}' for part in node.values)
        if isinstance(node, ast.Name):  # a module constant holding (part of) the message
            value = getattr(dedalo_module, node.id, '')
            return value if isinstance(value, str) else ''
        if isinstance(node, ast.BinOp):
            return text_of(node.left) + text_of(node.right)
        return ' '.join(filter(None, map(text_of, ast.iter_child_nodes(node))))

    def visit(node: ast.AST, function: str, parameters: set[str]) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
            parameters = {a.arg for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
        if isinstance(node, ast.Return) and node.value is not None and (text := text_of(node.value)).strip():
            found.append((node.lineno, function, parameters, text))
        for child in ast.iter_child_nodes(node):
            visit(child, function, parameters)

    visit(tree, '', set())
    return found


def test_every_returned_message_names_the_schema_arguments():
    """The sweep covers refusals no call above reaches; the vocabulary comes from the registered tools."""
    tools = _tools()
    every_hidden = set().union(*map(_internal, tools.values()))
    assert every_hidden, 'premise: some schema names differ from the Python ones'
    texts = _returned_texts()
    assert any('REFUSED' in text for *_, text in texts), 'premise: the refusals are in the sweep'
    wrong = []
    for line, function, parameters, text in texts:
        # A tool and the helpers that receive its arguments speak of their own parameters.
        if names := _wrong_names(text, tools, every_hidden & parameters):
            wrong.append(f'{line} {function}: {sorted(names)} in {text[:90]!r}')
    assert wrong == [], '\n'.join(wrong)


# --- 3. the requested clone was run ------------------------------------------------------------------

URL = 'https://github.com/acme/tool.git'
CLONE = f'git clone {URL}'
REQUEST = f'Set the tool up so that this works:\n\n```\n$ {CLONE}\n```\n'


def _left_open(command: str) -> bool:
    history = [vc.execution_record('bash', {'command': command}, 'ok')]
    listed = any(written == CLONE for _, written, _ in judge.request_commands(REQUEST, history))
    assert listed == (CLONE in judge.request_command_facts(REQUEST, history)), 'the judge reads the same fact'
    return listed


# Each form comes with near misses that never clone the requested URL: accepting them is no cure.
@pytest.mark.parametrize('ran, near_misses', [
    (f'URL={URL}; git clone "$URL"',
     [f'URL={URL}; echo git clone "$URL"', f'URL={URL}; git ls-remote "$URL"',
      f'URL={URL}; OTHER=https://github.com/acme/other.git; git clone "$OTHER"']),
    (f'for u in {URL}; do git clone "$u"; done',
     [f'for u in {URL}; do echo git clone "$u"; done', f'for u in {URL}; do git ls-remote "$u"; done']),
    (f'echo {URL} | xargs git clone',
     [f'echo {URL} | xargs echo git clone', f'echo {URL} | xargs git ls-remote',
      'echo https://github.com/acme/other.git | xargs git clone']),
    (f'cat <<< hi\n{CLONE}',
     [f'cat <<< "{CLONE}"', f'cat <<< hi\necho {CLONE}']),
], ids=['variable', 'for-loop', 'xargs', 'after-here-string'])
def test_the_clone_counts_as_run(ran, near_misses):
    assert _left_open('ls /srv'), 'premise: the request command is tracked'
    for command in near_misses:
        assert _left_open(command), f'the requested URL was never cloned by: {command}'
    assert not _left_open(ran), f'this ran the request command: {ran}'
