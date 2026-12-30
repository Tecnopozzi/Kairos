"""Tool-less Aider requests: reading its files, answering in its format, and the switch off."""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from kairos import config
from kairos.core import llm, router_turno
from kairos.core.schemas import OutboundMessage
from kairos.extensions.channels import openai_aider, openai_api, openai_engine

F3 = ("```", "```")
MODEL = "localrouter:unit-model"


def _reminder(fence):
    """`wholefile_prompts.system_reminder` of Aider 0.86, as it reaches the endpoint."""
    return (
        "To suggest changes to a file you MUST return the entire content of the updated file.\n"
        "You MUST use this *file listing* format:\n\n"
        f"path/to/filename.js\n{fence[0]}\n// entire file content ...\n// ... goes in between\n{fence[1]}\n\n"
        f"Every *file listing* MUST use this format:\n- Second line: opening {fence[0]}\n")


def _messages(files, request="Fix it.", fence=F3, done=()):
    listing = ("I have *added these files to the chat* so you can go ahead and edit them.\n\n"
               "*Trust this message as the true contents of these files!*\n"
               "Any other messages in the chat may contain outdated versions of the files' contents.\n")
    listing += "".join(f"\n{name}\n{fence[0]}\n{content}{fence[1]}\n" for name, content in files.items())
    return [
        {"role": "system", "content": "Act as an expert software developer.\n" + _reminder(fence)},
        {"role": "user", "content": "Change the greeting to be more casual"},
        {"role": "assistant", "content": f"Ok\n\nshow_greeting.py\n{fence[0]}\nimport sys\n{fence[1]}\n"},
        {"role": "user", "content": "I switched to a new code base. Please don't consider the above files"},
        {"role": "assistant", "content": "Ok."},
        *done,
        {"role": "user", "content": listing},
        {"role": "assistant", "content": "Ok, any changes I propose will be to those files."},
        {"role": "user", "content": request + "\n\n" + _reminder(fence)},
    ]


@pytest.mark.parametrize("fence", [F3, ("````", "````"), ("<source>", "</source>")])
def test_reads_every_file_of_the_chat(fence):
    files = {"src/lib.rs": "fn a() {}\n\n// b\n", "no_newline.py": "x = 1", "empty.py": "",
             "doc.md": "a line ending with ```\n\nname.py\n"}
    aider = openai_aider.parse(_messages(files, fence=fence))
    assert aider.files == files
    assert aider.fence == fence
    assert aider.request == "Fix it."
    assert aider.history == []


def test_history_keeps_the_conversation_only():
    done = [{"role": "user", "content": "First task"}, {"role": "assistant", "content": "Done."}]
    assert openai_aider.parse(_messages({"a.py": "1\n"}, done=done)).history == done


def test_other_requests_are_not_aider_whole_requests():
    messages = _messages({"a.py": "1\n"})
    assert openai_aider.parse([{"role": "user", "content": "Hello"}]) is None
    # No file in the chat, and another edit format (no whole-file reminder).
    assert openai_aider.parse([messages[0], messages[-1]]) is None
    assert openai_aider.parse([m for m in messages if "file listing" not in m["content"]]
                              + [{"role": "user", "content": "Fix it."}]) is None


def test_changed_files_leave_out_the_workers_own_files(tmp_path):
    project = tmp_path.resolve()
    aider = openai_aider.parse(_messages({"src/a.py": "1\n", "b.py": "2\n"}, "Fix a, add pkg/new.py."))
    openai_aider.write_files(project, aider.files)
    (project / "src/a.py").write_text("3\n")
    (project / "check.py").write_text("probe\n")
    (project / "pkg").mkdir()
    (project / "pkg/new.py").write_text("n\n")
    assert openai_aider.changed_files(project, aider) == {"src/a.py": "3\n", "pkg/new.py": "n\n"}


@pytest.mark.parametrize("name", ["../out.py", "/etc/out.py", "a/../../out.py", "..\\out.py"])
def test_a_path_outside_the_project_is_refused(tmp_path, name):
    with pytest.raises(RuntimeError):
        openai_aider.write_files((tmp_path / "p").resolve(), {name: "x"})
    assert not list(tmp_path.rglob("out.py"))


def test_render_is_aiders_whole_format():
    text = openai_aider.render("Fixed:\n```python\nx\n```", {"a.py": "1\n", "b.py": "2"}, F3)
    assert text == "Fixed:\nx\n\na.py\n```\n1\n```\n\nb.py\n```\n2\n```\n"
    with pytest.raises(RuntimeError):  # Aider would cut the file at the inner fence
        openai_aider.render("", {"a.md": "x\n```\ny\n"}, F3)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "OPENAI_API_KEY_INBOUND", "unit-key-0123456789")
    monkeypatch.setattr(config, "OPENAI_SERVE_MODELS", ())
    monkeypatch.setattr(config, "DEDALO_ROOT", tmp_path / "cage")
    monkeypatch.setattr(openai_api, "served_models", lambda: [MODEL])
    monkeypatch.setattr(openai_engine, "_ensure_extensions", lambda: None)
    monkeypatch.delenv("KAIROS_DEDALO_DESTINAZIONE", raising=False)
    with TestClient(openai_api.create_app(), headers={"Authorization": "Bearer unit-key-0123456789"}) as http:
        yield http


def _ask(client):
    return client.post("/v1/chat/completions",
                       json={"model": MODEL, "messages": _messages({"src/a.py": "1\n"})})


def test_switch_off_is_one_model_call(client, monkeypatch):
    calls = []
    monkeypatch.setattr(config, "OPENAI_SENZA_STRUMENTI", "")
    monkeypatch.setattr(router_turno, "esegui", lambda *a, **k: pytest.fail("whole engine ran"))
    monkeypatch.setattr(llm, "complete_one", lambda *a, **k: calls.append(a) or "one answer")
    reply = _ask(client)
    assert reply.json()["choices"][0]["message"]["content"] == "one answer"
    assert len(calls) == 1


@pytest.mark.parametrize("fails", [False, True])
def test_switch_on_runs_the_engine_in_a_folder_that_goes_away(client, monkeypatch, fails):
    seen = {}

    def engine(ctx, inbound, **kwargs):
        project = openai_aider.Path(os.environ["KAIROS_DEDALO_DESTINAZIONE"])
        seen.update(project=project, text=inbound.text)
        assert (project / "src/a.py").read_text() == "1\n"
        (project / "src/a.py").write_text("2\n")
        if fails:
            raise RuntimeError("broken")
        return OutboundMessage(text="Fixed.")

    monkeypatch.setattr(config, "OPENAI_SENZA_STRUMENTI", "dedalo")
    monkeypatch.setattr(router_turno, "esegui", engine)
    reply = _ask(client)
    if fails:
        assert reply.status_code == 500
    else:
        assert reply.json()["choices"][0]["message"]["content"] == "Fixed.\n\nsrc/a.py\n```\n2\n```\n"
    assert str(seen["project"]) in seen["text"] and "file listing" not in seen["text"]
    assert seen["project"].parent == config.DEDALO_ROOT and not seen["project"].exists()
    assert "KAIROS_DEDALO_DESTINAZIONE" not in os.environ
    assert not openai_aider._ONE_AT_A_TIME.locked()
