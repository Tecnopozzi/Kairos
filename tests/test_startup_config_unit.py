"""Startup configuration as a newcomer meets it: environment, .env file, missing key."""
import os
import subprocess
import sys


def _run(tmp_path, code: str, **env: str) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if not k.startswith(('KAIROS_', 'LOCALROUTER_'))}
    base.update(KAIROS_PROJECT_DIR=str(tmp_path), KAIROS_USO='modello', **env)
    return subprocess.run([sys.executable, '-c', code], env=base, capture_output=True,
                          text=True, timeout=120)


def test_router_base_ending_with_v1_is_normalised(tmp_path):
    out = _run(tmp_path, 'from kairos import config; print(config.localrouter_servers()["casa"]["base"])',
               LOCALROUTER_API_BASE='http://127.0.0.1:8080/v1/')
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == 'http://127.0.0.1:8080'


def test_exported_variable_wins_over_env_file(tmp_path):
    (tmp_path / '.env').write_text('KAIROS_OPENAI_PORT=1111\n', encoding='utf-8')
    out = _run(tmp_path, 'from kairos import config; print(config.OPENAI_PORT)', KAIROS_OPENAI_PORT='2222')
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == '2222'


def test_missing_inbound_key_exits_with_one_line(tmp_path):
    out = _run(tmp_path, 'from kairos.engine_cli import main; main()')
    assert out.returncode != 0
    assert 'Traceback' not in out.stderr
    assert out.stderr.strip().count('\n') == 0
    assert 'KAIROS_OPENAI_API_KEY' in out.stderr
