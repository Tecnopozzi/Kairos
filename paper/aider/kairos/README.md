# The model inside Kairos: the black boxes

| Folder | Content |
|---|---|
| `exercises/<language>/<exercise>.tar.zst` | the 225 runs counted by the paper |
| `set_aside/` | first outcome of the 31 exercises that were played again after faults of the pod (see [`../README.md`](../README.md)) |
| `interrupted/` | 15 runs cut short when the pod stopped or was restarted: no outcome, never counted |
| `server_calls.jsonl.zst` | one line per call of the whole race, 22,900 in all, with the server's counters and no text |
| `engine_commit.txt` | commit of the engine, in the private repository |

Open one with `zstd -dc --long=27 go/book-store.tar.zst | tar -xf -`.

| File in an archive | Content |
|---|---|
| `results.json` | outcome: `tests_outcomes` has one entry per try; `cache_kairos` has the token counts by role |
| `turn1.calls.jsonl`, `turn2.calls.jsonl` | every call to the model: full request (`richiesta`), full answer (`risposta`) with the server's `timings`; between them, the commands the engine ran (`tipo: dedalo_esecuzione`) and its own events |
| `turn1.trace.jsonl`, `turn2.trace.jsonl` | what Kairos decided, phase by phase |
| `log.txt` | log of the bench: messages sent, answer, output of the tests. Not kept for `set_aside/` and `interrupted/` |
| `solution/` | the code as Kairos left it |

A turn is one message to Kairos: the exercise, then the test errors if the first try failed. Twelve exercises have one turn more than tries.

The keys of the records are in Italian, as the engine wrote them: `quando` when, `fase` role, `ms` duration, `richiesta` request, `risposta` answer.
The first call of a turn, with `max_tokens` 1, only fills the cache (`segnalibro_a`).

Changed for publication: the field `richiesta_raw_b64` is gone, after checking that in each call it repeated `richiesta`; in the logs the label of
the simulated user is `[user]`; one path of the author's machine became `/opt/bench-aider`. The paths under `/workspace` and `/root` are those of the rented pod.
