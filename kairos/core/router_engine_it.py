"""Lessico italiano per riconoscere appunti interni dell'orientamento."""

from __future__ import annotations

import re

_ETICHETTA = r"(?:RICONNESSIONE(?:\s+CONTESTO)?|CONTESTO|AZIONE(?:\s+RICHIESTA)?|PIANO|CONTEXT|(?:REQUESTED\s+)?ACTION|PLAN)"

INTESTAZIONE_APPUNTI = re.compile(
    rf"(?im)^\s*(?:\[{_ETICHETTA}\]|\*\*{_ETICHETTA}\*\*\s*:?)\s*$"
)
CAMPO_PROFILO = re.compile(r"(?im)^\s*(?:Utente|Tono|User|Tone)\s*:")
MARCATORE_CERCA = re.compile(r"(?im)^\s*(?-i:SEARCH)\s*:\s*\S")
#: «[CERCA: …]» scritto da chi legge la richiesta. Dal 01/10 (l'admin) non esce piu'
#: all'utente col risultato del web: la ricerca la fa il daimon che dichiara la
#: capacita' sotto, come gli altri, e poi parla D.
CERCA_QUADRE = re.compile(r"\[\s*(?-i:SEARCH)\s*:\s*(.+?)\]", re.IGNORECASE | re.DOTALL)
CAPACITA_DEL_CERCA = "browse_web"
VOCE_PIANO = re.compile(
    r"(?im)^\s*\d+[.)]\s*(?:Cerco|Verifico|Controllo|Consulto|Analizzo|"
    r"Individuo|Trovo|"
    # 17/10: con le istruzioni in inglese il modello scrive i suoi appunti in inglese
    r"(?:I(?:'ll| will)\s+)?(?:Search|Check|Verify|Look\s+up|Consult|Analy[sz]e|Identify|Find))\b"
)
SCELTA_ESPLICITA = re.compile(
    r"(?im)^\s*(?:Dimmi tu|Cosa vuoi che faccia|Quale preferisci|"
    r"Tell me|What would you like me to do|Which (?:one )?do you prefer)\b"
)
# Un GENERA_FILE per un formato da ufficio non produce niente (il marcatore fa
# solo testo, pdf, json, csv): il file lo fa dedalo (Labirinto 30/09, Excel).
# Neanche un PDF scritto a mano («%PDF-1.4 …»): il marcatore lo impagina come
# testo e consegna un file vuoto di senso (Labirinto 30/09, sudoku).
# Nemmeno il codice sorgente: senza Dedalo nessuno lo prova, e sul banco external-task
# l'orientamento scriveva un bottle_song.py vuoto in chat invece di passare a lui (30/09).
# ponytail: elenco fisso dei formati d'ufficio; se GENERA_FILE ne impara uno, va tolto da qui.
GENERA_FILE_FORMATO_DEDALO = re.compile(
    r'\[(?-i:CREATE_FILE\s+name)="[^"]+\.(?:xlsx|xls|docx|doc|pptx|ppt|png|jpe?g|svg|py|go|java|js|ts|rs|cpp|cc|c|h|rb|sh)"|'
    # anche dopo un titolo, un BOM o l'apertura di un blocco di codice
    r'\[(?-i:CREATE_FILE\s+name)="[^"]+"\][^\[]{0,300}?%PDF-',
    re.IGNORECASE,
)
# ponytail: riconoscimento IT/EN; le altre lingue restano al modello.
# L'annuncio di un file senza marcatore e' mancato qualunque cosa segua (una
# tabella in chat non e' l'Excel promesso).
ANNUNCIO_FILE = re.compile(
    r"[^\n]{0,40}?\b(?:genero|creo|preparo|produco|realizzo|"
    r"(?:generare|creare|preparare|produrre|realizzare)|"
    r"(?:I(?:'ll| will)|let me|I am going to|I'm going to)\s+(?:now\s+)?(?:generate|create|prepare|produce|make))"
    r"\s+(?:[\w']+\s+){0,3}?"
    r"(?:file|pdf|excel|word|documento|foglio|grafico|presentazione|"
    r"document|spreadsheet|chart|presentation)\b",
    re.IGNORECASE,
)
# Una risposta che e' SOLO «Vediamo il progetto e i test.»: il lavoro non e'
# cominciato (30/09, external-task dentro Kairos). Solo se e' tutta la risposta: in
# testa a una spiegazione «Vediamo…» e' normale.
SOLO_ANNUNCIO = re.compile(
    r"(?:Vediamo|Guardo|Leggo|Analizzo|Esamino|Apro|Controllo|Verifico|"
    r"Let me (?:see|look|read|check|open|analy[sz]e)|Let's (?:see|look))\b[^\n.!?:]{0,150}\.",
    re.IGNORECASE,
)
AZIONE_ANNUNCIATA = re.compile(
    r"(?im)^\s*(?:"
    r"Procedo\s+con\s+(?:la\s+)?ricerca|"
    r"Procedo\s+a\s+(?:generare|creare|preparare|produrre|realizzare)\b|"
    r"Ora\s+(?:verifico|cerco|controllo|genero|creo|preparo|produco|realizzo)\b|"
    r"(?:Te|Ve)\s+(?:lo|la|li|le)\s+preparo\s+subito\b|"
    r"Cerco\s+(?:ora|subito|online|sul\s+web|gli?\s+orari|le\s+tariffe|"
    r"il\s+numero|un\s+contatto)\b|"
    r"I(?:'ll| will)\s+(?:now\s+)?(?:search|look\s+up|check|generate|create|prepare|produce|make)\b|"
    r"(?:Now\s+)?(?:Let\s+me|I(?:'m|\s+am)\s+going\s+to)\s+(?:search|look\s+up|check)\b|"
    r"Proceeding\s+(?:with\s+the\s+search|to\s+(?:generate|create|prepare))\b"
    r")"
)

INCAPACITA_CAPACITA = re.compile(
    r"(?:"
    r"\bnon\s+(?:so\s+(?:come\s+)?|posso\s+|sono\s+in\s+grado\s+di\s+|"
    r"riesco\s+a\s+(?:\w+\s+){0,2}?|"
    r"ho\s+(?:ancora\s+)?(?:la\s+)?capacit[aà]\s+di\s+)"
    r"(?:generare|creare|produrre|inviare|fare|convertire|stampare)\s+"
    # Solo davanti a un file: «non posso creare contenuti di quel tipo», «non
    # riesco a stampare direttamente», «non posso fare una diagnosi» sono
    # rifiuti o limiti veri, non capacita' da costruire (review cloud 30/09).
    r"(?:[\w']+\s+){0,3}?(?:file|pdf|document[oi]|excel|fogli?o?|grafic[oi]|"
    r"presentazion[ei]|immagin[ei]|word|e-?mail)\b|"
    r"\bnon\s+ho\s+(?:lo|uno|gli|degli)\s+strument[oi]\s+(?:per|di|che)\b|"
    r"\bnon\s+ho\s+[^.!?\n]{0,30}\btasto\s+magico\b[^.!?\n]{0,20}"
    r"\bche\s+(?:genera|crea|produce|invia|fa|converte|stampa)\b|"
    r"\bI\s+(?:can(?:no|')t|am\s+not\s+able\s+to|don't\s+know\s+how\s+to|am\s+unable\s+to)\s+"
    r"(?:generate|create|produce|send|make|convert|print)\s+(?:[\w']+\s+){0,3}?"
    r"(?:files?|pdfs?|documents?|excel|spreadsheets?|charts?|presentations?|images?|word|e-?mails?)\b|"
    r"\bI\s+(?:don't|do\s+not)\s+have\s+(?:a|the|any)\s+tools?\s+(?:to|for|that)\b"
    r")",
    re.IGNORECASE,
)

CORREZIONE_APPUNTI = (
    "You wrote internal notes. Either answer the user directly, or "
    "write ONLY the marker (for example SEARCH: <query>)."
)
# Inglese del catalogo messages.router.appunti_ripetuti; a runtime passa da __().
RISPOSTA_APPUNTI_RIPETUTI = (
    "I got stuck preparing the answer: can you repeat?"
)
CORREZIONE_INCAPACITA = (
    "You answered that you can't do it. Do not stop there and do not ask: hand "
    "the work to the demiurgo by writing only «HANDOFF demiurgo: <the user's "
    "request>». It decides whether to do it on the fly or learn it."
)
CORREZIONE_AZIONE_ANNUNCIATA = (
    "You announced an action without doing it: either do it with the right marker "
    "(CREATE_FILE, HANDOFF demiurgo, ...) or answer without announcing it."
)

ISTRUZIONE_ARIANNA = """\
The text above ends with a work plan. The person's profile and memory are already
in Guscio B of the same prompt. Correct the plan ONLY when a relevant past
preference, habit or correction requires a change.
An explicit habit that contradicts the day, place or format of the plan is
relevant: move the step to respect it.
Do not give a second opinion and do not add ideas with no personal information.

If nothing is relevant, answer exactly: INVARIATO
Otherwise answer only with the corrected plan, without the === PIANO === marker.
Keep the format, the «done when» criteria, the executors and the «WHEN DONE» line."""

# 08/10 sera, banco del Demiurgo: con la sola regola nel prompt il Demiurgo chiedeva
# all'utente anche dove la richiesta non lo dice (percorso delle foto, dettagli di
# zipper). La domanda prima del lavoro passa solo se la richiesta invita a chiedere.
# ponytail: italiano e inglese; un file per lingua quando ne servono altre.
INVITO_A_CHIEDERE = re.compile(
    r"\b(?:chiedimi|chiedi(?:mi)?\s+prima|prima\s+(?:di\s+\w+\s+)?(?:chiedi|conferma)\w*|"
    r"confermami|fammi\s+sapere\s+prima|domandami|"
    r"ask\s+me|check\s+with\s+me|confirm\s+with\s+me|before\s+\w+ing\s*,?\s*ask)\b",
    re.IGNORECASE,
)
