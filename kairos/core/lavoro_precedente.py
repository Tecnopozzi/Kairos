"""Finestra di Dedalo: lavoro recente e pagine precedenti richiamate in coda."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from agno.models.message import Message

logger = logging.getLogger(__name__)
_MARCATORE = re.compile(r'^EARLIER_WORK[ \t]*$', re.MULTILINE)
_AVVISO = '[Previous work: '


def _voci_del_registro(passi: list[list[Message]]) -> list[list[Message]]:
    """Log entries of Guscio C for a Dedalo restarted fresh, which has no steps of its own yet.

    after `daimon.conversazione_piena` the restart carried the whole C
    (260,894 characters, one material message per entry) with no assistant step to archive:
    ContestoInsufficienteError. Entries follow the log header and precede the task; the header,
    the material before it and the task stay whole.
    """
    from kairos.core.gusci import REGOLE_REGISTRO
    from kairos.core.llm import ETICHETTA_MATERIALE

    intestazione = REGOLE_REGISTRO.split('\n', 1)[0]
    materiale = f'{ETICHETTA_MATERIALE}\n'
    inizio = next((i for i, p in enumerate(passi) if p[0].role == 'user'
                   and str(p[0].content or '').startswith(materiale + intestazione)), None)
    if inizio is None:
        return []
    voci = []
    for passo in passi[inizio + 1:]:
        if passo[0].role != 'user' or not str(passo[0].content or '').startswith(materiale):
            break
        voci.append(passo)
    return voci


@dataclass
class LavoroPrecedente:
    """Archivio del solo turno; ciascun passaggio contiene tutti i suoi risultati tool."""

    omessi: list[list[Message]] = field(default_factory=list)
    budget: int = 0
    limite: int = 0
    richiesta_pendente: bool = False

    @staticmethod
    def peso(messages: list[Message]) -> int:
        """Byte del payload, inclusi argomenti e id; niente stima caratteri/4."""
        return len(json.dumps([
            {k: getattr(m, k, None) for k in ('role', 'content', 'tool_calls', 'tool_call_id')}
            for m in messages
        ], ensure_ascii=False, default=str).encode('utf-8'))

    def avviso(self) -> Message:
        """Forma ed esempio in una sola riga, nella lingua del lavoro."""
        return Message(role='assistant', content=(
            f'{_AVVISO}{len(self.omessi)} earlier steps available. '
            'To read the next earlier block, reply with this line alone'
            ': EARLIER_WORK. <example>EARLIER_WORK</example>]'
        ))

    def taglia(self, messages: list[Message], causa: BaseException, *, budget_byte: int | None = None) -> bool:
        """Tiene tutti i compiti e il suffisso di passaggi interi che entra con margine."""
        from kairos.core.router_engine import _BUDGET_CONTESTO, _FINESTRA_ERRORE, _sforamento_contesto

        if not _sforamento_contesto(causa):
            return False
        # Un passo assistant e TUTTI i risultati consecutivi sono indivisibili.
        passi: list[list[Message]] = []
        for m in messages:
            if str(m.content or '').startswith(_AVVISO):
                continue
            if m.role == 'tool' and passi and passi[-1][0].role == 'assistant':
                passi[-1].append(m)
            else:
                passi.append([m])
        lavoro = [p for p in passi if p[0].role == 'assistant'] or _voci_del_registro(passi)
        if not lavoro:
            return False
        totale = self.peso(messages)
        corrente: BaseException | None = causa
        self.budget = totale // 2
        self.limite = totale * 2 // 3
        while corrente is not None:
            trovato = _FINESTRA_ERRORE.search(str(corrente)) or _BUDGET_CONTESTO.search(str(corrente))
            if trovato:
                # Il rapporto misurato include anche testa strumenti e template.
                finestra = totale * int(trovato[2]) // max(int(trovato[1]), 1)
                self.budget = finestra * 3 // 5
                self.limite = finestra * 4 // 5
                break
            corrente = corrente.__cause__ or corrente.__context__
        if budget_byte is not None:
            self.limite = budget_byte
            self.budget = budget_byte * 3 // 4
        archiviabili = {id(p) for p in lavoro}
        protetti = [m for p in passi if id(p) not in archiviabili for m in p]
        # Il materiale fisso puo' gia' occupare oltre il 60%: si usa fino
        # all'80% per conservare anche il passo piu' recente che vi entra.
        minimo = self.peso(protetti) + self.peso(lavoro[-1]) + 512
        if budget_byte is not None and minimo > self.limite:
            return False  # La pagina appena letta deve essere vista prima di archiviarla.
        self.budget = min(self.limite, max(self.budget, minimo))
        esclusi: list[list[Message]] = []
        # Si tolgono solo i passi vecchi: i messaggi system/user restano interi.
        rimasti = list(passi)
        for passo in lavoro:
            rimasti.remove(passo)
            esclusi.append(passo)
            prova = [m for p in rimasti for m in p]
            if self.peso(prova) + 512 <= self.budget:
                break
        if self.peso(prova) + 512 > self.budget:
            return False  # Il COMPITO da solo non entra: nessun taglio silenzioso.
        self.omessi.extend(esclusi)
        indice = next(i for i, m in enumerate(messages) if m is esclusi[0][0])
        # L'avviso prende il posto del lavoro vecchio; compiti e dati sono identici.
        prima = {id(m) for m in messages[:indice]}
        confine = sum(id(m) in prima for m in prova)
        messages[:] = [*prova[:confine], self.avviso(), *prova[confine:]]
        logger.warning('prosecuzione oltre contesto: conservato il lavoro recente, %d passaggi disponibili', len(self.omessi))
        return True

    def recupera(self, messages: list[Message], risposta: str) -> bool:
        """Stesso protocollo testuale di R12, con pagine di lavoro anziche' taglie."""
        if not _MARCATORE.search(risposta) or not self.omessi:
            return False
        aggiunti = [Message(role='assistant', content=risposta)]
        # Le pagine restano entro l'80% della finestra misurata; il resto
        # serve alla generazione e ai risultati degli strumenti.
        tetto = min(self.budget * 4 // 3, self.limite or self.budget * 4 // 3)
        n = 0
        for passo in reversed(self.omessi):
            if self.peso([*messages, *aggiunti, *passo]) + 512 > tetto:
                break
            aggiunti.extend(passo)
            n += 1
        if not n:
            # La pagina richiesta e' il nuovo lavoro in coda. Se esaurisce
            # ancora la finestra, invoke applica lo stesso recupero: conserva
            # questo passo recente, senza spezzarlo ne' perdere il COMPITO.
            aggiunti.extend(self.omessi[-1])
            n = 1
        self.omessi = self.omessi[:-n]
        if self.omessi:
            aggiunti.append(self.avviso())
        else:
            aggiunti.append(Message(role='assistant', content='[Previous work loaded completely. Continue the task using these records.]'))
        messages.extend(aggiunti)
        return True

    def collega(self, model: Any) -> None:
        """Intercetta la lista vera di Agno, anche nelle prosecuzioni del tool-loop."""
        invoca = model.invoke

        def invoke(*args: Any, **kwargs: Any) -> Any:
            from kairos.extensions.observability import inferenze

            fase, _ = inferenze.corrente()
            # R6b: il Ciclope riusa intenzionalmente lo stesso modello caldo,
            # ma il suo giudizio non cambia l'archivio privato di Dedalo.
            if fase and fase != 'C:dedalo':
                return invoca(*args, **kwargs)
            messages = args[0] if args else kwargs['messages']
            if self.richiesta_pendente:
                self.richiesta_pendente = False
                self.recupera(messages, 'EARLIER_WORK')

            def chiama() -> Any:
                try:
                    return invoca(*args, **kwargs)
                except Exception as causa:
                    if not self.taglia(messages, causa):
                        raise
                    # Un retry per rifiuto; mai rieseguire strumenti conclusi.
                    return invoca(*args, **kwargs)

            risposta = chiama()
            # Anche un modello che chiede sempre pagine ha un limite nel run.
            # Una pagina puo' riempire la finestra e archiviare altro lavoro.
            pagine = len(self.omessi)
            while (pagine and not getattr(risposta, 'tool_calls', None)
                   and self.recupera(messages, str(risposta.content or ''))):
                pagine -= 1
                risposta = chiama()
            if (getattr(risposta, 'tool_calls', None) and self.omessi
                    and _MARCATORE.search(str(risposta.content or ''))):
                # Prima Agno completa gli strumenti; la pagina verra' dopo i
                # risultati, senza spezzare la coppia o perdere il marcatore.
                self.richiesta_pendente = True
                risposta.content = _MARCATORE.sub('', str(risposta.content or '')).strip()
            return risposta

        model.invoke = invoke
