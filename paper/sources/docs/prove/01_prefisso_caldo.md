# Prova 01 — Il prefisso caldo: −72% di token ricalcolati per turno

**Misurato il 31/08/2026.** Modello `lmstudio:gemma-4-26b-a4b-it` su RTX 5060 Ti
16 GB, llama.cpp b10299, `--parallel 1`, `-c 32768`. Scope `prova`.

## Cosa dimostra

Un turno di Kairos fa 5-6 chiamate al modello (classificazione, orientamento,
uno o piu' daimon, sintesi, risposta). Se ogni chiamata ricomincia il prompt da
capo, la GPU rimacina lo stesso materiale cinque volte. Montando i prompt in
modo che **condividano il prefisso dal primo token**, il server lo riusa.

| | prima | dopo |
|---|---|---|
| token **ricalcolati** per turno | 19.401 | **5.401** |
| il daimon riusa | `cache_n = 1` (nulla) | **79,5%** |

Il criterio era stato fissato **prima** della misura: «sotto i 10.000».

## Come ci si e' arrivati

Otto ipotesi falsificate una per una (i tool rompono la cache, l'ordine dei
tool, lo swap di modello, i job in sottofondo, il prefisso parziale...). Nessuna
era la causa. La risposta e' arrivata dal lato server, con `/apply-template`,
che mostra il prompt **come lo rende davvero il chat template**:

| sequenza | riuso |
|---|---|
| stesso prefisso, coda diversa, senza tools | 99% |
| prefisso comune, poi con tools | 98% |
| 6 tools → 20 tools, stesso prefisso | riuso OK |
| **system diversi dal carattere 0** | **0%** |
| **stesso testo in `system` in una chiamata e in `user` nell'altra** | **0%** |

Contano **due sole cose**:

1. il blocco lungo dev'essere identico **dalla prima riga**, non «in gran parte»;
2. lo stesso testo dev'essere **sempre nello stesso ruolo** — se sta in `system`
   in una chiamata e dentro il messaggio `user` in un'altra, il template
   riscrive l'inizio del turno e la cache muore.

Era il caso del daimon: riceveva la conversazione nel messaggio utente mentre
gli altri gusci la ricevevano nel system.

## Perche' il numero e' credibile

- letto da **`timings.prompt_n`** della risposta del server — i token che la GPU
  ha davvero macinato — non da `usage.prompt_tokens`, che conta anche i riusati
  (vedi [prova 05](05_metodo.md));
- un turno di riscaldamento buttato via prima di leggere;
- Kairos **spento** durante la misura (gira sotto systemd e si rilancia da solo:
  serve `systemctl --user stop`, un `kill` non basta);
- criteri fissati prima, non scelti dopo aver visto i numeri.

## Il contesto che rende il numero interessante

Sullo stesso banco: **prefill ~2.480 token/s, generazione ~73 token/s**. Un
token generato costa **34 volte** un token di prefill. Ecco perche' il prefisso
caldo conta ma non e' tutto: la partita vera si gioca anche su quanto si genera.
