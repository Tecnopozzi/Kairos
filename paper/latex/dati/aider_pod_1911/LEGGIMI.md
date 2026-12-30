# Aider Polyglot sul pod A100, 19/11/2026: i due bracci per esercizio

- Nudo: `20261119-1316/moe/nudo` (qwen3.6-35b-a3b via endpoint OpenAI, `edit_format` whole).
- Kairos: `20261119-2105/moe/kairos`, motore `184ca8fa35c6a97a84555bd9e9ff0d1e234c5369` (`kairos_commit.txt`).
- `nudo.jsonl`, `kairos.jsonl`: una riga per esercizio (225 ciascuno). `risultati_per_esercizio.tar.zst`: i
  `.aider.results.json` originali.
- `nudo_server_calls.jsonl`: `chiamate_nudo.jsonl` dell'archivio, una riga per chiamata del nudo coi contatori del server
  (1.023 chiamate, 4.097.576 token di ingresso in `prompt`). Aider da solo ne conta 2.848.688: le chiamate fuori dalle sue chat gli mancano.

Conti (28/12, dai file qui sopra): entro due tentativi (regola standard di Aider) nudo 103, Kairos 139;
appaiati: 60 solo Kairos, 24 solo nudo, McNemar esatto p = 1,1e-4. Al primo tentativo nudo 45, Kairos 71
(40 solo Kairos, 14 solo nudo, p = 5,4e-4). ⚠️ I 103/139 sono a DUE tentativi, non a un passaggio.
