"""Modello M250 del server llama.cpp: un posto attivo e copie intere in RAM.

Derivato da materiale/claude2_2312/M250_prove/srv.py. Non misura tempi.
La simulazione usa solo i prompt; validate ricostruisce anche continuazioni
mancanti usando cache_n misurato e lo dichiara nel risultato.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import gzip
import json
from pathlib import Path
import re

import jinja2
from tokenizers import Tokenizer

ASSETS = Path(__file__).with_name('model_assets')


class PromptTokenizer:
    """Tokenizer e template Qwen3.6-35B-A3B usati nella prova M250, solo CPU."""

    def __init__(self, tokenizer=ASSETS / 'tokenizer.json.gz', template=ASSETS / 'chat_template.jinja'):
        path = Path(tokenizer)
        raw = gzip.decompress(path.read_bytes()).decode() if path.suffix == '.gz' else path.read_text(encoding="utf-8")
        self.tokenizer = Tokenizer.from_str(raw)
        env = jinja2.Environment(trim_blocks=True, lstrip_blocks=True, extensions=['jinja2.ext.loopcontrols'])
        def fail(message):
            raise ValueError(message)
        env.globals['raise_exception'] = fail
        env.filters['tojson'] = lambda value, **_: json.dumps(value, ensure_ascii=False)
        self.template = env.from_string(re.sub(r'\{%-?\s*(end)?generation\s*-?%\}', '', Path(template).read_text(encoding="utf-8")))
        self.im_start = self.tokenizer.token_to_id('<|im_start|>')
        self.user = self.ids('user')[0]

    def ids(self, text):
        return self.tokenizer.encode(text, add_special_tokens=False).ids

    def prompt(self, body):
        body = deepcopy(body)
        for message in body['messages']:
            if message['role'] == 'developer':
                message['role'] = 'system'
            if message.get('content') is None:
                message['content'] = ''
            for call in message.get('tool_calls') or []:
                arguments = call['function']['arguments']
                if isinstance(arguments, str):
                    call['function']['arguments'] = json.loads(arguments or '{}')
        for tool in body.get('tools') or []:
            tool.get('function', {}).pop('strict', None)  # Il server non lo serializza.
        text = self.template.render(messages=body['messages'], tools=body.get('tools'),
                                    add_generation_prompt=True, enable_thinking=False, preserve_thinking=True)
        return self.ids(text)


def lcp(left, right):
    """Lunghezza del prefisso comune."""
    for index, (a, b) in enumerate(zip(left, right)):
        if a != b:
            return index
    return min(len(left), len(right))


class Server:
    """Port del modello srv.py: cap limita le copie RAM, escluso il posto attivo."""

    def __init__(self, im_start, user, *, ram=True, cap=None):
        self.im_start, self.user = im_start, user
        self.tok, self.ck, self.mem = [], set(), []
        self.ram, self.cap = ram, cap

    def call(self, prompt, generated=()):
        shared = lcp(self.tok, prompt)
        if self.ram and self.tok and shared / len(self.tok) < .5:
            self.mem = [entry for entry in self.mem if lcp(entry[0], self.tok) < len(entry[0])]
            self.mem.append((self.tok, set(self.ck)))
            best_kept, best_input, best = shared / len(self.tok), shared / len(prompt), None
            for entry in self.mem:
                length = lcp(entry[0], prompt)
                kept = length / len(entry[0])
                if kept >= .25 and best_kept < kept and best_input < length / len(prompt):
                    best_kept, best_input, best = kept, length / len(prompt), entry
            if best is not None:
                self.mem.remove(best)
                self.tok, self.ck = best
                shared = lcp(self.tok, prompt)
        if self.cap is not None:
            self.mem = self.mem[-self.cap:] if self.cap else []
        if shared == len(self.tok) and shared < len(prompt) and shared:
            cached = shared
        else:
            cached = max((k for k in self.ck if k <= min(shared, len(prompt) - 1)), default=0)
        starts = {k for k in range(len(prompt) - 1)
                  if prompt[k] == self.im_start and prompt[k + 1] == self.user and k >= cached}
        self.ck = {k for k in self.ck if k <= cached} | starts | {len(prompt) - 4}
        self.tok = prompt + list(generated[:-1])
        return cached


def simulate(capture, copies, tokenizer):
    """Stima senza output generati o contatori misurati; cache fredda per braccio."""
    if copies < 1:
        raise ValueError('copies must be at least 1')
    arms = {}
    for arm, calls in capture['arms'].items():
        server = Server(tokenizer.im_start, tokenizer.user, ram=copies > 1, cap=copies - 1)
        total = cached = 0
        for call in calls:
            prompt = tokenizer.prompt(call['body'])
            total += len(prompt)
            # M250 opt.py: 16 token opachi; niente riuso dell'output generato.
            # Una coda vuota fingerebbe un prefisso intero riusabile senza bookmark.
            cached += server.call(prompt, [-1] * 16)
        arms[arm] = {'calls': len(calls), 'prompt_tokens': total, 'cached_tokens': cached,
                     'recomputed_tokens': total - cached}
    return {'simulation': True, 'model': 'M250 llama.cpp whole-prompt cache model',
            'tokenizer': 'Qwen/Qwen3.6-35B-A3B', 'copies': copies, 'cold_per_arm': True,
            'generated_output_reuse': False, 'opaque_completion_tokens': 16, 'history': capture.get('history', 'native'), 'arms': arms}


def validate(capture, measured, tokenizer):
    """Regressione M250: ordine reale continuo e continuazioni tool mancanti inferite."""
    by_arm = {}
    for call in measured['calls']:
        by_arm.setdefault(call['arm'], []).append(call)
    rows = []
    for arm, calls in capture['arms'].items():
        assert len(calls) == len(by_arm[arm])
        for call, actual in zip(calls, by_arm[arm]):
            generated = tokenizer.ids(actual['answer'] or '')
            count = actual['timings']['predicted_n']
            if len(generated) < count - 1:
                generated = [-1] * count
            rows.append({'prompt': tokenizer.prompt(call['body']), 'generated': generated, 'actual': actual})
    inferred = 0
    for index, row in enumerate(rows):
        cached = row['actual']['timings']['cache_n']
        for previous in reversed(rows[:index]):
            length = len(previous['prompt'])
            if (previous['generated'][:1] == [-1] and lcp(previous['prompt'], row['prompt']) == length
                    and length < cached <= length + len(previous['generated']) - 1):
                previous['generated'] = row['prompt'][length:cached] + [-1]
                inferred += 1
                break
    server = Server(tokenizer.im_start, tokenizer.user)
    cache_matches = prompt_matches = 0
    for row in rows:
        prompt_matches += len(row['prompt']) == row['actual']['usage']['prompt_tokens']
        cache_matches += server.call(row['prompt'], row['generated']) == row['actual']['timings']['cache_n']
    return {'calls': len(rows), 'prompt_matches': prompt_matches, 'cache_matches': cache_matches,
            'inferred_continuations': inferred}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sim = sub.add_parser('simulate')
    sim.add_argument('--input', type=Path, required=True)
    sim.add_argument('--copies', type=int, required=True)
    sim.add_argument('--tokenizer', type=Path, default=ASSETS / 'tokenizer.json.gz')
    sim.add_argument('--template', type=Path, default=ASSETS / 'chat_template.jinja')
    args = parser.parse_args()
    if args.copies < 1:
        parser.error('--copies must be at least 1')
    print(json.dumps(simulate(json.loads(args.input.read_text(encoding="utf-8")), args.copies,
                             PromptTokenizer(args.tokenizer, args.template)), indent=2))


if __name__ == '__main__':
    main()
