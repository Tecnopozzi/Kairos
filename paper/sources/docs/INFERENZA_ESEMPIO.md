# Un'inferenza vera dentro il motore a gusci

> Per la presentazione. Un turno vero, chiamata per chiamata, dal messaggio
> dell'utente alla risposta: orientamento → demiurgo → Dedalo (otto giri) → Ciclope →
> Dedalo → D. Fonte: la scatola nera del banco Aider del 01/10 sera, raccolta 4,
> esercizio `go/bottle-song` (codice `prova/insieme-0110`, motore con segnalibri e taglie),
> file `worktrees/wt-insieme/data/tracce/banco_aider/20261001-202723-63.scatola.jsonl`.
> I numeri (token in cache, token nuovi) sono quelli che il server ha restituito.

## Come leggere i segni

| segno | significa |
|---|---|
| `【A】` `【B】` `【RICHIESTA】` `【C0】` `【C:demiurgo】` … | un **guscio**: un messaggio a sé, che resta identico byte per byte finché serve |
| `【COMPITO】` | il prompt di chi agisce adesso: sta **in fondo**, esiste solo nelle sue chiamate |
| `【LAVORO】` | le chiamate a strumenti del daimon attuale e i loro risultati, in coda al compito |
| ⚙ **MOTORE** | qui decide il **codice**, non il modello (deterministico) |
| ◇ **MOTORE (può)** | qui il codice interviene solo se succede qualcosa (un guasto, un ripetersi, un tetto) |
| 🔖 | segnalibro: una chiamata da 1 token che lascia il server fermo alla fine del prompt, cosi' la chiamata dopo calcola solo il nuovo |

**cache** = token gia' calcolati che il server riusa · **nuovi** = token che deve calcolare adesso.

---

## Il confronto in una riga

**Situazione attuale (agente classico):** a ogni chiamata il modello riceve tutto insieme —
prompt di sistema megalitico + tutta la chat + knowledge base + 55 strumenti — e lo ricalcola
quasi tutto ogni volta.

**Motore a gusci:** lo stesso materiale e' tagliato in gusci messi in fila **dal piu' stabile
al piu' volatile**; chi agisce mette il suo compito **in fondo**; il server riusa tutto cio'
che sta sopra e calcola solo l'ultimo pezzo.

---

## 0 · Prima di qualunque modello — il motore prepara i gusci

⚙ **MOTORE** — costruisce la pila (codice, nessuna inferenza):

```
【A】          system  9.961 car  regole comuni + elenco di TUTTI i 56 strumenti + i daimon
                                  identico per ogni utente e ogni turno (R3, R4)
【B】          user       92 car  chi scrive: nome, memoria sua           (solo fatti, R2)
【ORA】        user      219 car  l'ora, il filone del discorso
【RICHIESTA】  user    2.572 car  il messaggio dell'utente, alla lettera: ULTIMO materiale
```
(Ordine deciso da Luca il 02/10: la richiesta e' l'ultimo materiale prima del compito. Il
turno qui sotto e' del 01/10, quando l'ora stava ancora dopo la richiesta: nelle pile delle
sezioni seguenti `【B-ora】` va letto subito prima di `【RICHIESTA】`.)
(In una chat vera fra B e RICHIESTA ci sono anche **【B1】【B2】…**: la storia, uno scambio
per guscio, R10. Qui il banco parte da zero, quindi non ce ne sono.)

⚙ **MOTORE** — sceglie quali strumenti si possono **eseguire** in ogni fase (R4: l'elenco in
testa e' sempre lo stesso, cambia solo cosa si puo' usare).

---

## 1 · Segnalibro di A

| # | fase | cache | nuovi | generati |
|---|---|---:|---:|---:|
| 1 | 🔖 segnalibro_a | 8.220 | **13** | 1 |

⚙ **MOTORE** — una chiamata da un token con solo `【A】`: tiene A calda. Costa 13 token perche'
A era gia' in cache dal turno prima.

---

## 2 · Orientamento — chi legge la richiesta

```
【A】【B】【RICHIESTA】【B-ora】【COMPITO orientamento】(3.556 car)
```

| # | fase | cache | nuovi | generati |
|---|---|---:|---:|---:|
| 2 | 🔖 orientamento | 8.220 | 1.610 | 1 |
| 3 | orientamento | 9.826 | **4** | 102 |

Il modello risponde: `DISCORSO: esercizio-programmazione-risolvere` … e passa al demiurgo.

⚙ **MOTORE** — legge i **marcatori** della risposta, non il testo: `PASSO A <daimon>`,
`RISPONDI:`, `CHIEDO:`, `DISCORSO:`, `RIPESCA:`. E' il codice a decidere chi parte (R1b:
l'orientamento non parla mai all'utente).

◇ **MOTORE (può)** — `CHIEDO:` ferma il turno e fa la domanda; `RIPESCA:` rimonta la storia
vecchia; `ALTRO DISCORSO:` cambia B (B e' l'unico guscio che si sostituisce invece di crescere).

---

## 3 · Demiurgo — decide come si fa il lavoro

```
【A】【B】【RICHIESTA】【B-ora】【C0 registro】【COMPITO demiurgo】(5.428 car)
```

| # | fase | cache | nuovi | generati |
|---|---|---:|---:|---:|
| 4 | 🔖 C:demiurgo | 8.944 | 1.566 | 1 |
| 5 | C:demiurgo | 10.506 | **4** | 60 |

Risponde: `PASSO A dedalo: Leggi il file bottle_song.go nel progetto …`

⚙ **MOTORE** — il compito dell'orientamento **sparisce**; resta il suo registro in `【C0】`.

◇ **MOTORE (può)** — **istruzioni a taglie** (R12): se il demiurgo scrive
`ISTRUZIONI: piano` (o `capacita`), il motore lo richiama aggiungendo in coda solo quel pezzo
di regole (~700 token), invece di tenerle sempre nel compito. Qui non serviva: esercizio su
un progetto esistente → direttamente a Dedalo.

◇ **MOTORE (può)** — un daimon con strumenti che risponde **senza** usarne nessuno ha solo
descritto il lavoro: il motore lo rifa' una volta con l'etichetta «senza strumenti» (R8b).

---

## 4 · Dedalo — il ciclo di lavoro (otto giri)

```
【A】【B】【RICHIESTA】【B-ora】【C0】【C:demiurgo】(303 car: il risultato, non il suo prompt)
【COMPITO dedalo】(3.902 car)
【LAVORO】 → chiamata a strumento → risultato → chiamata → risultato → …  (cresce SOLO in coda)
```

| # | fase | cache | nuovi | generati | cosa fa il modello |
|---|---|---:|---:|---:|---|
| 6 | 🔖 C:dedalo | 9.135 | 1.126 | 1 | (compito di Dedalo: calcolato una volta) |
| 7 | C:dedalo | 10.257 | **4** | 99 | `diario_progetto`, `stato_progetto` |
| 8 | 🔖 | 10.359 | **56** | 1 | |
| 9 | C:dedalo | 10.411 | **4** | 176 | 3 × `esegui_comando` (legge i file) |
| 10 | 🔖 | 10.590 | 837 | 1 | (i file letti: 3.000 car di contenuto nuovo) |
| 11 | C:dedalo | 11.423 | **4** | 570 | `esegui_task` (scrive il codice) |
| 12 | 🔖 | 11.423 | 1.331 | 1 | (il codice scritto + il diff: contenuto nuovo) |
| 13 | C:dedalo | 12.750 | **4** | 68 | `esegui_comando` (prova a compilare) |
| 14 | 🔖 | 12.821 | **45** | 1 | |
| 15 | C:dedalo | 12.862 | **4** | 94 | «Go non e' installato…» |
| 16 | 🔖 | 12.959 | 236 | 1 | |
| 17 | C:dedalo | 13.191 | **4** | 141 | `consegna_file` |
| 18 | 🔖 | 13.335 | **44** | 1 | |
| 19 | C:dedalo | 13.375 | **4** | 48 | `consegna_file` |

**Cosa mostra la tabella:** sopra Dedalo e' tutto in cache. Ogni giro calcola solo cio' che
e' appena arrivato (44–236 token quando sono poche righe; 837–1.331 quando arriva un file o un
diff: contenuto davvero nuovo), poi la generazione parte con **4** token nuovi.

⚙ **MOTORE** — **segnalibro di fine prompt** (R11) prima di ogni generazione (le righe 🔖).

⚙ **MOTORE** — esegue gli strumenti, **non** il modello: `esegui_comando` solo da whitelist,
dentro la gabbia del progetto, mai con una shell; `esegui_task` scrive i file e restituisce il
diff; `consegna_file` verifica che il file esista prima di consegnarlo.

◇ **MOTORE (può)** — i **tetti della finestra** (`daimon.py`): risultato troppo lungo → tagliato,
con l'avviso «vista INCOMPLETA: non riscrivere il file da qui»; stessa chiamata ripetuta tre
volte o finestra piena → il ciclo si ferma.

◇ **MOTORE (può)** — guardie sul risultato di `esegui_task`: «STOP: stesso diff del giro
prima» (non si avanza); «NOMI TOLTI: …» (hai cancellato funzioni che c'erano); file generati
(`__pycache__`, `target/`…) fuori dal diff.

◇ **MOTORE (può)** — compilatore assente: Go, Rust e Java girano nell'immagine Docker del
banco; se non c'e' nemmeno quella, lo strumento risponde «NON VERIFICABILE» e Dedalo deve
scrivere «non verificato». (Questo turno e' di prima della correzione: si vede alla riga 15,
dove Dedalo dice «Go non e' installato» e consegna lo stesso.)

---

## 5 · Ciclope — chi controlla che si avanzi

```
【A】【B】【RICHIESTA】【B-ora】【C0】【C:demiurgo】【COMPITO ciclope】(4.309 car: i passi fatti + la domanda)
```

| # | fase | cache | nuovi | generati |
|---|---|---:|---:|---:|
| 20 | 🔖 ciclope | 9.222 | 1.434 | 1 |
| 21 | ciclope | 10.652 | **4** | 80 |

Risponde in JSON: `{"uscita": "avanza", "motivo": "Il codice e' stato scritto…"}`

⚙ **MOTORE** — **quando** chiamare il Ciclope lo decide il codice: dopo uno strumento fallito,
quando un daimon viene richiamato, e comunque ogni `CICLOPE_OGNI_DAIMON` (5) daimon. Il
Ciclope vede solo il tratto di lavoro dall'ultimo controllo.

⚙ **MOTORE** — legge il verdetto (`avanza`, `gira_a_vuoto`, …) e decide se continuare o
fermare il lavoro.

---

## 6 · Dedalo riprende

| # | fase | cache | nuovi | generati |
|---|---|---:|---:|---:|
| 22 | 🔖 C:dedalo | 9.222 | **4.236** | 1 |
| 23 | C:dedalo | 13.454 | 4 | 72 |

⚠️ **Il punto aperto**, ed e' bene mostrarlo. Il Ciclope **ha preso il posto** di Dedalo:
la sua chiamata (sezione 5) e' il materiale fino a `【C:demiurgo】` + il suo compito, senza il
compito e il lavoro di Dedalo. Il server ha una sola cache, e al prompt del Ciclope ha buttato
tutto cio' che c'era dopo `【C:demiurgo】`. Quando Dedalo riprende col suo prompt di prima,
riparte da 9.222 e ricalcola **4.236 token** di compito e lavoro. Succede in 52 chiamate su 688
della raccolta 4: ogni volta che due daimon, o un daimon e il Ciclope, si alternano.

Provato il 02/10: due posti sul server (`--parallel 2`) non cambiano niente; il Ciclope messo
in coda, in una sonda, nemmeno. Ma dentro il ciclo di Dedalo gli stessi segnalibri reggono,
quindi l'errore e' nella nostra costruzione della chiamata, non nel server.

**Come deve essere (regola R6b, decisa il 02/10):** il Ciclope e' un giro in piu' del ciclo,
non un cambio di strada.

```
Dedalo, giro 7:   …【C:demiurgo】【COMPITO dedalo】【LAVORO: 7 giri】
                                                              🔖 segnalibro
Ciclope:          …【C:demiurgo】【COMPITO dedalo】【LAVORO: 7 giri】【COMPITO ciclope】
                                                                    (calcola solo questo)
                                                              🔖 segnalibro
Dedalo riprende:  …【C:demiurgo】【COMPITO dedalo】【LAVORO: 7 giri】(+ traccia minima del Ciclope)
                                                    (cache intatta: calcola solo il nuovo)
```

⚙ **MOTORE** — oltre ad `avanza`, `gira_a_vuoto` (avviso, poi a D) e `non_ce_la_facciamo` (si
chiede alla persona), il Ciclope avra' **`cambia_strada`**: il motore butta il lavoro fatto
dopo il demiurgo, aggiunge l'appunto del Ciclope («non prendere questa strada») e riparte da
li'.

**Fatto il 02/10 (in produzione).** La causa era nostra, in tre pezzi: il Ciclope prendeva il
prompt di Dedalo di *prima* della chiamata che Dedalo aveva appena generato (il server doveva
tornare indietro); usava `tool_choice: none` (testa diversa); e il diario di Dedalo faceva una
chiamata al modello a parte che svuotava l'unica cache. Misurato su go/alphametics, otto
interventi del Ciclope: il Ciclope calcola **323-647** token, Dedalo dopo di lui **29-222**
(erano 4.236).

---

## 7 · D — l'unico che parla all'utente

```
【A】【B】【RICHIESTA】【B-ora】【C0】【C:demiurgo】【C:dedalo】(1.036 car: il risultato)
【C: Fatti verificati del turno】(555 car)
【COMPITO D】(8.555 car: chi e' Kairos, il tono, il profilo della persona)
```

| # | fase | cache | nuovi | generati |
|---|---|---:|---:|---:|
| 24 | 🔖 D | 9.222 | 2.727 | 1 |
| 25 | D | 11.945 | **4** | 168 |

Risponde: «Ho completato l'implementazione della funzione `Recite` nel file `bottle_song.go`…»

⚙ **MOTORE** — compito e lavoro di Dedalo sono **spariti**; restano solo i risultati in C (R7).
Nessuna «sintesi» intermedia: D legge tutti i risultati, gia' in cache (R1c).

⚙ **MOTORE** — scrive `【Fatti verificati del turno】`: quali daimon hanno lavorato, quali
strumenti sono andati OK o falliti, quali file sono stati prodotti. Li ricava dal registro
delle chiamate, non dal racconto dei daimon: un fatto che il codice conosce non si chiede al
modello (R8).

⚙ **MOTORE** — **Kairos esiste solo qui** (R1): identita', tono, profilo della persona stanno
solo nel compito di D; in A, B e C non c'e' mai «Kairos».

---

## 8 · Dopo la risposta

⚙ **MOTORE** — guardia d'uscita: controlla che la risposta non citi file inesistenti o
artefatti non prodotti.

⚙ **MOTORE** — marcatori d'uscita: `[GENERA_FILE]` crea un documento (mai se un file e' gia'
stato consegnato, mai vuoto), `[IMMAGINE:]`, `[INOLTRA]`, la memoria.

⚙ **MOTORE** — lo scambio (richiesta + risposta) diventa il guscio **【Bn+1】** del turno dopo,
in coda: la storia cresce senza ricalcolare quella vecchia (R10).

---

## I numeri del turno

| | |
|---|---|
| chiamate al modello | 25 (13 vere + 12 segnalibri) |
| token **calcolati** in tutto | 15.309 |
| di cui compiti, calcolati una volta per fase (righe 2, 4, 6, 20, 24) | 8.463 |
| di cui contenuto davvero nuovo: file letti, codice, diff (righe 10, 12, 16) | 2.404 |
| di cui persi alla ripresa dopo il Ciclope (riga 22) | 4.236 |
| di cui tutto il resto (segnalibro di A, giri brevi, generazioni) | ~200 |
| tempo del turno (esercizio) | 39,3 s |

Lo stesso tipo di turno il 01/10 mattina, prima dei segnalibri: **34.010** token calcolati,
68 s (esercizio matrix, misurato).
