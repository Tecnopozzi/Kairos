"""Modello M250 del server llama.cpp: un posto attivo e copie intere in RAM.

`ByteServer` (M290) limits the RAM by size, as the real server does with --cache-ram.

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
import sys

import jinja2
from tokenizers import Tokenizer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripted_chat import interleaved  # noqa: E402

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
        self.tool_response = self.ids('<tool_response>')[0]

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
    """Lunghezza del prefisso comune (bisezione: il confronto fra fette e' in C)."""
    low, high = 0, min(len(left), len(right))
    if left[:high] == right[:high]:
        return high
    while high - low > 1:
        middle = (low + high) // 2
        if left[low:middle] == right[low:middle]:
            low = middle
        else:
            high = middle
    return low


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


class ByteServer:
    """llama.cpp b12676, one slot: the prompts kept in RAM are limited by size (--cache-ram), oldest out first.

    A kept prompt weighs its state plus its checkpoints. Qwen3.6-35B-A3B is hybrid: 30 linear layers whose whole
    state is copied in every checkpoint, 10 attention layers with a q8_0 KV cache. Source: tools/server/
    server-slot-sched.cpp (alloc, load, select) and server-context.cpp (checkpoints) of that build.
    """

    CHECKPOINT = 30 * 4 * (128 * 128 * 32 + 3 * (2 * 128 * 16 + 128 * 32))  # bytes: 62.8 MiB
    TOKEN = 10 * 2 * 2 * 256 * 34 // 32  # bytes of q8_0 KV for one token
    CHECKPOINTS, UBATCH, BATCH = 32, 1024, 2048

    def __init__(self, tokenizer, cache_mib=8192):
        self.im_start, self.user, self.tool = tokenizer.im_start, tokenizer.user, tokenizer.tool_response
        self.limit = cache_mib * 2 ** 20
        self.tok, self.ck, self.mem = [], [], []

    def size(self, entry):
        return self.CHECKPOINT * (1 + len(entry[1])) + self.TOKEN * len(entry[0])

    def _save(self):
        if any(lcp(entry[0], self.tok) == len(self.tok) for entry in self.mem):
            return
        new = (self.tok, self.ck)
        if self.size(new) > self.limit:
            return
        self.mem = [entry for entry in self.mem if lcp(entry[0], self.tok) < len(entry[0])]
        while self.mem and sum(map(self.size, self.mem)) + self.size(new) > self.limit:
            self.mem.pop(0)
        self.mem.append(new)

    def _load(self, prompt):
        shared = lcp(self.tok, prompt)
        kept, similar, best = shared / len(self.tok), shared / len(prompt), None
        for entry in self.mem:
            length = lcp(entry[0], prompt)
            if length / len(entry[0]) >= .25 and kept < length / len(entry[0]) and similar < length / len(prompt):
                kept, similar, best = length / len(entry[0]), length / len(prompt), entry
        if best is not None:
            self.mem.remove(best)
            self.tok, self.ck = best

    def call(self, prompt, generated=()):
        shared, size = lcp(self.tok, prompt), len(prompt)
        if self.tok and (shared / size <= .1 or shared / len(self.tok) < .5):
            self._save()
            self._load(prompt)
            shared = lcp(self.tok, prompt)
        if shared == len(self.tok) and 0 < shared < size:
            cached = shared
        else:
            cached = max((k for k in self.ck if k <= min(shared, size - 1)), default=0)
        kept = [k for k in self.ck if k <= cached]
        # A tool result is written as a user message, but the server does not count it as one.
        starts = [k for k in range(cached, size - 2) if prompt[k] == self.im_start and prompt[k + 1] == self.user
                  and prompt[k + 3:k + 4] != [self.tool]]
        begin = cached
        while begin < size:
            stops = [k for k in starts if k == starts[-1] or not kept or k > kept[-1]]
            stops += [size - 4 - self.UBATCH, size - 4, begin + self.BATCH, size]
            end = min(k for k in stops if k > begin)
            near_end = size < end + self.UBATCH
            if begin and (begin in starts or near_end):
                kept = [k for k in kept if k != begin][-(self.CHECKPOINTS - 1):] + [begin]
            begin = end
        self.tok, self.ck = prompt + list(generated[:-1]), kept
        return cached


def replies(prompts, *, scripted):
    """The 16 tokens the server writes after each prompt: unknown, or the beginning of the scripted answer.

    With scripted=True they come from the first later prompt that continues this one: the model repeats the tool
    calls of the script most of the time (M281). The truth is between the two."""
    out = []
    for index, prompt in enumerate(prompts):
        following = next((later for later in prompts[index + 1:index + 100] if len(later) > len(prompt)
                          and later[:len(prompt)] == prompt), None) if scripted else None
        out.append(following[len(prompt):len(prompt) + 15] + [-1] if following else [-1] * 16)
    return out


def simulate(capture, copies, tokenizer, *, cache_mib=None, scripted=False):
    """Stima senza output generati o contatori misurati; cache fredda per braccio.

    Several users: same interleaving as `run.py replay`, one server for everybody. The limit is either `copies`
    whole prompts or, with `cache_mib`, the size of the RAM cache."""
    if cache_mib is None and copies < 1:
        raise ValueError('copies must be at least 1')
    arms = {}
    for arm, calls in capture['arms'].items():
        server = (Server(tokenizer.im_start, tokenizer.user, ram=copies > 1, cap=copies - 1) if cache_mib is None
                  else ByteServer(tokenizer, cache_mib))
        total = cached = 0
        users = {}
        calls = interleaved(calls)
        prompts = [tokenizer.prompt(call['body']) for call in calls]
        # M250 opt.py: 16 token opachi; niente riuso dell'output generato.
        # Una coda vuota fingerebbe un prefisso intero riusabile senza bookmark.
        for call, prompt, reply in zip(calls, prompts, replies(prompts, scripted=scripted)):
            total += len(prompt)
            reused = server.call(prompt, reply)
            cached += reused
            user = call.get('user', 1)
            users[user] = users.get(user, 0) + len(prompt) - reused
        arms[arm] = {'calls': len(calls), 'prompt_tokens': total, 'cached_tokens': cached,
                     'recomputed_tokens': total - cached, 'recomputed_by_user': users}
    if 'kairos' in arms:
        for row in arms.values():
            row['ratio_recomputed_over_kairos'] = row['recomputed_tokens'] / arms['kairos']['recomputed_tokens']
    return {'simulation': True, 'model': 'M250 llama.cpp whole-prompt cache model',
            'tokenizer': 'Qwen/Qwen3.6-35B-A3B', 'copies': copies if cache_mib is None else None, 'cache_mib': cache_mib, 'cold_per_arm': True,
            'generated_output_reuse': scripted, 'opaque_completion_tokens': 16, 'history': capture.get('history', 'native'),
            'users': capture.get('users', 1), 'arms': arms}


def validate(capture, measured, tokenizer, server=None):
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
            if (previous['generated'][:1] == [-1] and length < cached <= length + len(previous['generated']) - 1
                    and lcp(previous['prompt'], row['prompt']) == length):
                previous['generated'] = row['prompt'][length:cached] + [-1]
                inferred += 1
                break
    server = server or Server(tokenizer.im_start, tokenizer.user)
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
    limit = sim.add_mutually_exclusive_group(required=True)
    limit.add_argument('--copies', type=int, help='whole prompts kept, active one included')
    limit.add_argument('--cache-mib', type=int, help='RAM of the prompt cache, as --cache-ram of llama.cpp (default there: 8192)')
    sim.add_argument('--scripted', action='store_true', help='the server writes the beginning of the scripted answers')
    sim.add_argument('--tokenizer', type=Path, default=ASSETS / 'tokenizer.json.gz')
    sim.add_argument('--template', type=Path, default=ASSETS / 'chat_template.jinja')
    args = parser.parse_args()
    if args.copies is not None and args.copies < 1:
        parser.error('--copies must be at least 1')
    print(json.dumps(simulate(json.loads(args.input.read_text(encoding="utf-8")), args.copies,
                             PromptTokenizer(args.tokenizer, args.template),
                              cache_mib=args.cache_mib, scripted=args.scripted), indent=2))


if __name__ == '__main__':
    main()
