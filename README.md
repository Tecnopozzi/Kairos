# Kairos engine

Motore di ragionamento su Agno, con daimon, gusci di contesto e server compatibile OpenAI.
Distribuzione `kairos-engine`, import Python `kairos`. Licenza Apache 2.0.

## Avvio

Richiede Python 3.12 o successivo. Installa questa cartella con `pip install .` oppure
usa `uv sync --all-extras`. Imposta le variabili nell'ambiente o in un file `.env`
nella directory indicata da `KAIROS_PROJECT_DIR`.

```sh
export KAIROS_USO=modello
export KAIROS_OPENAI_API_KEY=replace-with-a-private-inbound-key
export LOCALROUTER_API_BASE=http://127.0.0.1:8080
export LOCALROUTER_API_KEY=replace-with-your-router-key
uv run kairos-engine
```

Su PowerShell, usa `$env:KAIROS_USO="modello"` e la stessa sintassi `$env:NOME="valore"`
per le altre variabili, poi `uv run kairos-engine`. Il server parte nativamente su
Windows: nessun requisito bash, fork o servizio POSIX per ascoltare HTTP.

```sh
curl -H "Authorization: Bearer YOUR_KEY" http://127.0.0.1:9201/v1/models
curl -H "Authorization: Bearer YOUR_KEY" -H 'Content-Type: application/json' \
  http://127.0.0.1:9201/v1/chat/completions \
  -d '{"model":"localrouter:YOUR_MODEL","messages":[{"role":"user","content":"Hello"}]}'
```

Controlla `KAIROS_OPENAI_PORT` nel file d'esempio; puoi cambiarla prima dell'avvio.
Il catalogo restituisce i modelli reali del router. La chiave inbound e' obbligatoria.
`KAIROS_OPENAI_MOTORE=intero` abilita il metodo completo per le richieste con tool:
i tool restano eseguiti dal client, che restituisce i risultati alla continuazione.

I provider inclusi sono openai, openrouter, anthropic, google, groq, ollama e
localrouter. Le chiavi cloud e gli endpoint si configurano via ambiente; nessun
file privato, profilo o catalogo locale e' necessario all'import. Il default
`KAIROS_SICUREZZA=protetto` rifiuta l'invio cloud se non e' registrato un filtro PII.
Per usare il cloud senza questo servizio opzionale imposta esplicitamente
`KAIROS_SICUREZZA=aperto`.

## Confini e dati

Il contesto OpenAI e' neutro: nessuna persona, memoria personale, Telegram, web UI,
voce o job periodico. Le conversazioni del canale restano in RAM; DB e tracce sono
runtime separati, sotto `KAIROS_DATA_DIR`. Senza override, i dati stanno nella
cartella utente (`LOCALAPPDATA/kairos` su Windows, `~/.local/share/kairos` altrove).

Eukairos installa anche la distribuzione personale: namespace Python standard
`pkgutil.extend_path`, file distinti e entry point per registrare configurazione,
contesto, servizi e daimon personali. In modo motore la discovery usa solo i file
appartenenti a `kairos-engine` (RECORD del wheel; cartella propria in editable),
anche quando entrambe le distribuzioni condividono `site-packages`.

Gli strumenti del client che usano `bash`, `${TMPDIR:-/tmp}`, `printf`, `mv` e
comandi shell richiedono un ambiente POSIX sul **client**. Questi strumenti non
sono una promessa di compatibilita' con cmd o PowerShell. Il trasporto HTTP del
server e' indipendente dalla shell del client.

## Autoanalisi e ganci

Il registry dei ganci e `kairos/extensions/hooks` fanno parte del motore.
L'autoanalisi Gnothi e' disponibile con `KAIROS_AUTOANALISI_MODELLO`, vuota per
impostazione predefinita. E' un'opzione di debug: usare Qwen4 locale o un modello
cloud di fascia alta; aggiunge latenza. Prima della consegna legge la scatola
nera paginata e salva `autoanalisi_<avvio>-<turno>.md` accanto al JSONL sotto
`KAIROS_TRACCE_ROOT`. Formula ipotesi provvisorie con evidenze, mai nella risposta
di D. Richiede una scatola nera disponibile; un errore viene registrato e lascia
proseguire il turno.

## Verifica

```sh
uv run --all-extras python tools/check_imports.py
uv run --all-extras pytest -o addopts="" -q tests
```

Questi sono soltanto i test della cartella motore. La release privata di Eukairos
aggiunge i controlli dell'agente completo e dei gusci su una traccia reale.
