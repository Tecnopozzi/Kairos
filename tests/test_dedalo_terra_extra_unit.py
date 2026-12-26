"""Extra edge cases for the grounded-values guard on Dedalo's local checks (dedalo_terra)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from kairos import config
from kairos.core import registries
from kairos.extensions.hooks import dedalo_terra as dt

REAL_FAIL = "Fix the code.\nFAILED test_x.py::test_a - AssertionError\n1 failed"


@pytest.fixture(autouse=True)
def _guard_on(monkeypatch):
    monkeypatch.setattr(config, "DEDALO_A_TERRA", True, raising=False)
    monkeypatch.setattr(config, "SCATOLA_NERA", False, raising=False)


def _tool(contenuto, file="check.py", **extra):
    return {"nome": "esegui_task", "argomenti": {"file": file, "contenuto": contenuto},
            "risultato": "PROPOSED CHANGES", **extra}


def _run_payload(*tools, evidence=REAL_FAIL, chi="dedalo", stato=None):
    return {"chi": chi, "stato": {} if stato is None else stato,
            "materiale_utente": evidence, "strumenti": list(tools)}


# --- small pure helpers -------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("'a  b'", "a b"),
    ('"x\\ny"', "x y"),
    ("plain\\ttext", "plain text"),
    ("'unterminated", "'unterminated"),
])
def test_normalizza(raw, expected):
    assert dt.normalizza(raw) == expected


def test_testo_da_argomenti_strips_heredoc_terminator():
    cmd = "cat > check.py << 'EOF'\nassert f() == 'zz'\nEOF"
    assert dt.testo_da_argomenti({"comando": cmd}) == "cat > check.py << 'EOF'\nassert f() == 'zz'"


def test_testo_da_argomenti_parses_json_and_python_literals():
    assert dt.testo_da_argomenti('{"file": "check.py", "contenuto": "x"}') == "x\ncheck.py"
    assert dt.testo_da_argomenti("{'comando': 'ls'}") == "ls"
    assert dt.testo_da_argomenti("not a mapping") == "not a mapping"
    assert dt.testo_da_argomenti(None) == ""


@pytest.mark.parametrize("text, expected", [
    ("python3 -c \"assert f() == 1\"", True),
    ("node -e 'expect(x)'", True),
    ("if __name__ == '__main__':\n    assert run()", True),
    ("src/app_test.go", True),
    ("python3 -c \"print(1)\"", False),
    ("main.py", False),
])
def test_sembra_check_locale(text, expected):
    assert dt.sembra_check_locale(text) is expected


@pytest.mark.parametrize("valore, evidenza, expected", [
    ("", "", True),
    ("7", "", True),
    ("Q", "", True),
    ("hello world", "xx world yy hello", True),
    ("hello world", "hello only", False),
    ("A B", "", False),
    ("ab", "", False),
])
def test_supportato(valore, evidenza, expected):
    assert dt.supportato(valore, evidenza) is expected


# --- extraction ---------------------------------------------------------------

def test_rust_some_number_is_extracted():
    assert "7" in [x.valore for x in dt.estrai_literal_attesi("assert_eq!(find(), Some(&7));")]


def test_rust_assert_eq_number_is_extracted_when_line_has_keyword():
    valori = [x.valore for x in dt.estrai_literal_attesi("assert_eq!(count(), 42); // expected")]
    assert "42" in valori


def test_rust_plain_assert_eq_number_is_extracted():
    assert "42" in dt.trova_non_fondati("check.rs\nassert_eq!(count(), 42);", "")


def test_array_field_yields_joined_expectation():
    valori = [x.valore for x in dt.estrai_literal_attesi('{ expected: ["AD", "BE"] }')]
    assert "AD BE" in valori


def test_format_templates_and_noise_lines_are_skipped():
    assert dt.trova_non_fondati('check.go\nif got != "x" { t.Errorf("want %q", "kept") }', "") == []
    assert dt.trova_non_fondati('check.py\nassert f() == "%d items"', "") == []


def test_print_noise_lines_are_skipped_even_with_keywords():
    assert dt.trova_non_fondati('check.go\nif got != want { t.Errorf("mismatch zzz") }', "") == []


def test_long_array_field_is_joined_beyond_plain_array_limit():
    a, b = "x" * 160, "y" * 160
    valori = [x.valore for x in dt.estrai_literal_attesi(f'{{ expected: ["{a}", "{b}"] }}')]
    assert f"{a} {b}" in valori


def test_trailing_newline_expectation_is_flagged():
    valori = dt.trova_non_fondati('check.py\nexpected = "abc\\n"', "abc")
    assert "FORMATO: literal expected termina con newline finale" in valori


def test_inline_check_body_is_examined():
    testo = "python3 -c 'assert solve(1) == \"forty\"'"
    assert "forty" in dt.trova_non_fondati(testo, "")


def test_not_a_check_yields_nothing():
    assert dt.trova_non_fondati('main.py\nassert f() == "zzz"', "") == []


def test_grounded_values_are_not_reported():
    assert dt.trova_non_fondati('check.py\nassert f() == "zzz"', "got zzz") == []


# --- fatto_motore -------------------------------------------------------------

def test_fatto_motore_caps_values_and_keeps_real_evidence_only():
    evidenza = ("FAILED tests/test_a.py:12 - AssertionError: expected 3\n"
                "    return expected  # tests/x.py:3\n"
                "nothing interesting\n")
    fatto = dt.fatto_motore([f"v{i}" for i in range(7)], evidenza)
    assert fatto.startswith(dt.FATTO_ATTESI_NON_FONDATI + "`v0`, `v1`, `v2`, `v3`, `v4` (+2)")
    assert "Real evidence: FAILED tests/test_a.py:12 - AssertionError: expected 3" in fatto
    assert "return expected" not in fatto
    assert "nothing interesting" not in fatto


def test_fatto_motore_evidence_capped_at_five_lines():
    evidenza = "\n".join(f"FAILED t.py:{i} AssertionError" for i in range(1, 9))
    fatto = dt.fatto_motore(["v"], evidenza)
    assert fatto.count("FAILED") == dt.MAX_RIGHE_EVIDENZA


def test_fatto_motore_without_evidence_has_no_suffix():
    assert dt.fatto_motore(["a"]) == dt.FATTO_ATTESI_NON_FONDATI + "`a`"


# --- decider B ----------------------------------------------------------------

def _decider(scelta, n):
    def decidi(**kwargs):
        decidi.kwargs = kwargs
        return SimpleNamespace(scelta=scelta, probabilita={"N": n, "Y": 1 - n})
    return decidi


def test_decider_y_with_low_n_is_grounded():
    decidi = _decider("Y", 0.2)
    fondato, dettaglio = dt.verifica_fatto_con_decisore(
        richiesta="REQ", risultato_dedalo="RES", valori_aperti=["abc"], decidi_fn=decidi)
    assert fondato is True and dettaglio == "B=Y N=0.20"
    assert "REQ" in decidi.kwargs["stato"] and "abc" in decidi.kwargs["stato"]
    assert len(decidi.kwargs["opzioni"]) == 2


def test_decider_y_with_high_n_is_not_grounded():
    fondato, _ = dt.verifica_fatto_con_decisore(
        richiesta="R", risultato_dedalo="S", valori_aperti=["a"], decidi_fn=_decider("Y", 0.51))
    assert fondato is False


def test_decider_n_exactly_half_is_still_grounded():
    fondato, _ = dt.verifica_fatto_con_decisore(
        richiesta="R", risultato_dedalo="S", valori_aperti=["a"], decidi_fn=_decider("Y", 0.5))
    assert fondato is True


def test_decider_n_choice_wins_even_with_low_n():
    fondato, _ = dt.verifica_fatto_con_decisore(
        richiesta="R", risultato_dedalo="S", valori_aperti=["a"], decidi_fn=_decider("N", 0.1))
    assert fondato is False


def test_decider_failure_is_not_grounded():
    def boom(**_k):
        raise RuntimeError("down")
    assert dt.verifica_fatto_con_decisore(
        richiesta="R", risultato_dedalo="S", valori_aperti=["a"], decidi_fn=boom,
    ) == (False, "B non disponibile")


def test_decider_state_truncates_dedalo_evidence():
    decidi = _decider("Y", 0.0)
    dt.verifica_fatto_con_decisore(
        richiesta="R", risultato_dedalo="x" * 7000 + "TAIL", valori_aperti=[], decidi_fn=decidi)
    assert "x" * 6000 in decidi.kwargs["stato"]
    assert "x" * 6001 not in decidi.kwargs["stato"]


# --- hooks --------------------------------------------------------------------

def test_hook_run_ignores_other_daimons_and_disabled_guard(monkeypatch):
    p = _run_payload(_tool('assert f() == "zzz"'), chi="demiurgo")
    dt._hook_run(p, None)
    assert p["strumenti"][0]["risultato"] == "PROPOSED CHANGES"
    monkeypatch.setattr(config, "DEDALO_A_TERRA", False, raising=False)
    p = _run_payload(_tool('assert f() == "zzz"'))
    dt._hook_run(p, None)
    assert p["strumenti"][0]["risultato"] == "PROPOSED CHANGES"


def test_hook_run_clears_evidence_without_real_output():
    stato = {"dedalo_terra": {"aperti": set(), "annunciati": set(), "evidenza": "old", "rifiuti": 0}}
    p = _run_payload(_tool('assert f() == "zzz"'), evidence="just a request", stato=stato)
    dt._hook_run(p, None)
    assert stato["dedalo_terra"]["evidenza"] == ""
    assert stato["dedalo_terra"]["aperti"] == set()


def test_hook_run_skips_failed_tool_calls_and_reads_alt_keys():
    failed = {"tool_name": "esegui_task", "tool_args": {"file": "check.py",
              "contenuto": 'assert f() == "failedcall"'}, "tool_call_error": True, "risultato": ""}
    ok = {"tool_name": "esegui_task", "tool_args": {"file": "check.py",
          "contenuto": 'assert f() == "okcall"'}, "risultato": "R"}
    p = _run_payload(failed, ok)
    dt._hook_run(p, None)
    assert p["stato"]["dedalo_terra"]["aperti"] == {"okcall"}
    assert "`okcall`" in ok["risultato"] and ok["risultato"].startswith("R\n")


def test_hook_run_announces_each_value_once():
    stato: dict = {}
    first = _tool('assert f() == "zzz"')
    dt._hook_run(_run_payload(first, stato=stato), None)
    assert dt.FATTO_ATTESI_NON_FONDATI in first["risultato"]
    second = _tool('assert f() == "zzz"')
    dt._hook_run(_run_payload(second, stato=stato), None)
    assert second["risultato"] == "PROPOSED CHANGES"
    third = _tool('assert g() == "yyy"')
    dt._hook_run(_run_payload(third, stato=stato), None)
    # The new announcement lists every open value, old ones included.
    assert "`yyy`" in third["risultato"] and "`zzz`" in third["risultato"]


def test_hook_signal_adds_rows_and_signature():
    stato = {"dedalo_terra": {"aperti": {f"v{i}" for i in range(6)}, "annunciati": set(),
                              "evidenza": REAL_FAIL, "rifiuti": 0}}
    p = dt._hook_signal({"chi": "dedalo", "stato": stato}, None)
    assert p["righe"][0] == "local checks unverified: v0, v1, v2, v3, v4 (+1)"
    assert p["righe"][1].startswith(dt.FATTO_ATTESI_NON_FONDATI)
    assert p["firma"] == ["local_checks_unverified:v0,v1,v2,v3,v4,v5"]


@pytest.mark.parametrize("stato", [
    {"dedalo_terra": {"aperti": {"v"}, "evidenza": "no real output"}},
    {"dedalo_terra": {"aperti": set(), "evidenza": REAL_FAIL}},
])
def test_hook_signal_silent_without_evidence_or_values(stato):
    p = dt._hook_signal({"chi": "dedalo", "stato": stato}, None)
    assert "righe" not in p and "firma" not in p


def test_hook_signal_ignores_other_daimons():
    stato = {"dedalo_terra": {"aperti": {"v"}, "evidenza": REAL_FAIL}}
    assert "righe" not in dt._hook_signal({"chi": "ciclope", "stato": stato}, None)


def test_hook_fatto_rejects_then_stops_on_second_refusal(monkeypatch):
    monkeypatch.setattr(dt, "verifica_fatto_con_decisore", lambda **_k: (False, "B=N N=0.90"))
    stato: dict = {}
    base = {"richiesta": REAL_FAIL, "segnale": "SIG", "valori": ["zzz"], "stato": stato}
    p = dt._hook_fatto(dict(base), None)
    assert p["fondato"] is False and p["dettaglio"] == "B=N N=0.90"
    assert p["fatto"].startswith(dt.FATTO_ATTESI_NON_FONDATI + "`zzz`")
    assert "stop" not in p
    p = dt._hook_fatto(dict(base), None)
    assert p["stop"] is True
    assert stato["dedalo_terra"]["rifiuti"] == 2


def test_hook_fatto_grounded_leaves_fatto_alone(monkeypatch):
    monkeypatch.setattr(dt, "verifica_fatto_con_decisore", lambda **_k: (True, "B=Y N=0.10"))
    p = dt._hook_fatto({"richiesta": REAL_FAIL, "valori": ["zzz"], "fatto": "ORIG"}, None)
    assert p["fondato"] is True and p["fatto"] == "ORIG"


@pytest.mark.parametrize("payload", [
    {"richiesta": REAL_FAIL, "valori": []},
    {"richiesta": "no real output here", "valori": ["zzz"]},
])
def test_hook_fatto_does_not_ask_b_without_values_or_evidence(monkeypatch, payload):
    def never(**_k):
        raise AssertionError("B must not run")
    monkeypatch.setattr(dt, "verifica_fatto_con_decisore", never)
    assert "fondato" not in dt._hook_fatto(payload, None)


def test_hook_fatto_disabled_guard(monkeypatch):
    monkeypatch.setattr(config, "DEDALO_A_TERRA", False, raising=False)
    monkeypatch.setattr(dt, "verifica_fatto_con_decisore", lambda **_k: (False, "x"))
    assert "fondato" not in dt._hook_fatto({"richiesta": REAL_FAIL, "valori": ["z"]}, None)


def test_register_hooks_is_idempotent():
    dt.registra_hooks()
    dt.registra_hooks()
    for punto, fn in (("daimon_run_facts", dt._hook_run), ("daimon_signal_facts", dt._hook_signal),
                      ("daimon_fatto_gate", dt._hook_fatto)):
        assert sum(e.fn is fn for e in registries._HOOKS.get(punto, ())) == 1


def test_rust_plain_assert_ne_number_is_extracted():
    assert "7" in [x.valore for x in dt.estrai_literal_attesi("assert_ne!(count(), 7);")]
    # A single digit counts as grounded by design; a longer one is reported.
    assert "42" in dt.trova_non_fondati("check.rs\nassert_ne!(count(), 42);", "")
