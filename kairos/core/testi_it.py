"""Testi prodotti direttamente dal motore."""

import random

RIPESCA_NON_RIUSCITO = (
    "Non riesco a recuperare quella parte della conversazione: me la ricordi?"
)

# ponytail: le altre lingue usano l'inglese; aggiungere dizionari quando servono.
TESTI = {
    "it": {
        'telegram_audio_placeholder': '🎤 Ho ricevuto il tuo messaggio vocale, ma non so ancora ascoltarlo. Presto imparerò! Per ora scrivimi pure.',
        'telegram_riavvio': '🔄 Kairos è stato riavviato.',
        'telegram_non_autorizzato': 'Non autorizzato.',
        'telegram_si': 'Sì: {voce}',
        'telegram_non_ora': 'Non ora',
        'telegram_topic': 'Questo non è il topic di un worker.',
        'telegram_chiarimento': 'Chiarimento salvato: tornerà nel prossimo digest.',
        'telegram_file': 'Non riesco a scaricare questo file: probabilmente supera i 20 MB, il limite di Telegram per i bot in scaricamento. Mandalo più leggero (es. comprimi il video) o condividilo diversamente.',
        'telegram_audio': "Non sono riuscito a capire l'audio, riprova.",
        'telegram_video': "Non sono riuscito a trascrivere l'audio del video, riprova.",
        'web_link': 'Se l’email è registrata, ti è arrivato un link: vale 15 minuti',
        'web_turno': 'un turno è in corso',
        'web_errore': 'Non ci sono riuscito: {errore}',
        "telegram_messaggio_non_disponibile": "Messaggio non più disponibile.",
        "telegram_scelta_non_valida": "Scelta non valida.",
        "promemoria_ora": "A che ora te lo ricordo? Dimmi per esempio «fra 10 minuti» o «alle 18:30».",
        "promemoria_conferma": "Ok, te lo ricordo alle {ora}{giorno}: {cosa}.",
        "promemoria_domani": " di domani", "promemoria_data": " del {data}",
        "promemoria_push": "⏰ Promemoria: {cosa}",
        "ripesca_non_riuscito": RIPESCA_NON_RIUSCITO,
        "aiuto": "Ciao! Sono Kairos. Scrivimi pure a voce o a testo, mandami foto, chiedimi di cercare sul web o di generare immagini.\n\nCosa so fare:\n{righe}\n\nComandi: {comandi}",
        "scusa": ("Scusa il ritardo, ero in cantina a guardare i vini.", "Eccomi, scusa — avevo le mani occupate.", "Scusa, ero dietro a una cosa e non ti ho sentito.", "Perdonami, stavo mettendo in ordine un po' di roba.", "Scusa, mi ero perso dietro ai miei archivi."),
        "chiacchierare": "chiacchierare", "chi": "Sei {name} — accesso: {access}.\n{nome}",
        "alias": "Per te sono «{alias}» (Kairos).", "kairos": "Per te sono Kairos.",
        "memoria_vuota": "Non ho ancora ricordi su di te.", "nome_attuale": "Ora per te sono «{alias}».",
        "nome_manca": "Dammi un nome: /nome Jarvis", "nome_fatto": "Fatto: per te d'ora in poi sono {alias}. 🙂",
    },
    "en": {
        'telegram_audio_placeholder': '🎤 I received your voice message, but I cannot listen to it yet. Please write to me for now.',
        'telegram_riavvio': '🔄 Kairos has restarted.',
        'telegram_non_autorizzato': 'Not authorized.',
        'telegram_si': 'Yes: {voce}',
        'telegram_non_ora': 'Not now',
        'telegram_topic': 'This is not a worker topic.',
        'telegram_chiarimento': 'Clarification saved: it will appear in the next digest.',
        'telegram_file': "I cannot download this file: it probably exceeds Telegram's 20 MB download limit for bots. Send a smaller file or share it another way.",
        'telegram_audio': "I couldn't understand the audio. Please try again.",
        'telegram_video': "I couldn't transcribe the video audio. Please try again.",
        'web_link': 'If the email is registered, a link has been sent to you: it is valid for 15 minutes',
        'web_turno': 'a turn is in progress',
        'web_errore': "I couldn't do it: {errore}",
        "telegram_messaggio_non_disponibile": "Message no longer available.",
        "telegram_scelta_non_valida": "Invalid choice.",
        "promemoria_ora": "When should I remind you? Please include a time.",
        "promemoria_conferma": "OK, I'll remind you at {ora}{giorno}: {cosa}.",
        "promemoria_domani": " tomorrow", "promemoria_data": " on {data}",
        "promemoria_push": "⏰ Reminder: {cosa}",
        "ripesca_non_riuscito": "I can't retrieve that part of the conversation: can you remind me?",
        "aiuto": "Hello! I am Kairos. Send me a voice or text message, photos, or ask me to search the web or generate images.\n\nWhat I can do:\n{righe}\n\nCommands: {comandi}",
        "chiacchierare": "chat", "chi": "You are {name} — access: {access}.\n{nome}",
        "alias": "For you I am «{alias}» (Kairos).", "kairos": "For you I am Kairos.",
        "memoria_vuota": "I don't have any memories about you yet.", "nome_attuale": "For you I am now «{alias}».",
        "nome_manca": "Give me a name: /nome Jarvis", "nome_fatto": "Done: from now on I am {alias} for you. 🙂",
        "scusa": "Sorry for the delay, I was looking through my archives.",
    },
}


def testo(chiave: str, lang: str, **valori: str) -> str:
    """Sceglie il testo destinato alla persona."""
    valore = TESTI["it" if lang == "it" else "en"][chiave]
    return (random.choice(valore) if isinstance(valore, tuple) else valore).format(**valori)
