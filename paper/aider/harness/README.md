# The harness of the Aider race

| File | What it does |
|---|---|
| `pod/Dockerfile` | the image: `llama-server` with CUDA, build b10298, plus the languages of the benchmark |
| `pod/avvio.sh` | starts everything on the pod: model, proxies, both arms, summaries |
| `pod/gara/aider_bench.patch` | our patch to Aider: shorter retries when the server fails, and jest pinned to 29.7.0 |
| `pod/gara/proxy.py` | sits before the server and writes one line per call; with `--forza` it fixes the settings of the bare arm |
| `pod/gara/esercizi.lista`, `requisiti_aider.txt`, `riassunto.py` | the 225 exercises, Aider's Python packages, the summary per exercise |
| `tools/banco_aider_kairos.py` | the Kairos arm: gives an exercise to Kairos, runs the tests, sends the errors back once |
| `tools/telegram_finto.py`, `tools/banco_dei_banchi/` | what the bench uses to talk to Kairos without a real chat channel |

Aider itself is not copied here. It is [Aider-AI/aider](https://github.com/Aider-AI/aider) at commit `5dc9490bb35f9729ef2c95d00a19ccd30c26339c`
(0.86.3.dev) with the patch above; the exercises are [Aider-AI/polyglot-benchmark](https://github.com/Aider-AI/polyglot-benchmark) at `7e0611e`.

`avvio.sh` is the version at the end of the race. Its repairs during the race, for the Kairos arm only: standard input closed for the tests, Gradle warmed up and a
longer limit per call (900 s), pytest and jest on the path, an identity for git, finished projects moved out of the workspace. The bare arm had ended before them.
Comments are in Italian. Paths of the author's machine became `/opt/...`, the address of the private repository and one chat id were removed.

## Play the bare arm again

On a machine with a GPU, in the image of the `Dockerfile`. The model is `Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf` (13,211,155,424 bytes) from
`unsloth/Qwen3.6-35B-A3B-GGUF`. With `H` as this folder:

```sh
git clone https://github.com/Aider-AI/aider /workspace/aider && cd /workspace/aider
git checkout 5dc9490bb35f9729ef2c95d00a19ccd30c26339c && git apply "$H/pod/gara/aider_bench.patch"
uv venv --python 3.11 /workspace/aider-venv && . /workspace/aider-venv/bin/activate
uv pip install -r "$H/pod/gara/requisiti_aider.txt" && uv pip install --no-deps -e .
ln -s /workspace/aider /aider
git clone https://github.com/Aider-AI/polyglot-benchmark /workspace/bench/polyglot-benchmark
git -C /workspace/bench/polyglot-benchmark checkout 7e0611e

llama-server -m Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf --alias qwen3.6-35b-a3b --host 127.0.0.1 --port 8080 \
  -c 65536 --parallel 1 -ngl 99 -ctk q8_0 -ctv q8_0 -fa on --jinja --reasoning-format deepseek &
python3 "$H/pod/gara/proxy.py" --porta 8082 --upstream http://127.0.0.1:8080 --log calls.jsonl --forza &

cat > /workspace/model-settings.yml <<'YML'
- name: openai/qwen3.6-35b-a3b
  edit_format: whole
  weak_model_name: openai/qwen3.6-35b-a3b
  use_temperature: false
  extra_params:
    extra_body: {chat_template_kwargs: {enable_thinking: false}}
    max_tokens: 32768
    timeout: 600
YML
AIDER_DOCKER=1 AIDER_BENCHMARK_DIR=/workspace/bench PYTHONPATH=. OPENAI_API_KEY=none OPENAI_API_BASE=http://127.0.0.1:8082/v1 \
  python benchmark/benchmark.py bare --model openai/qwen3.6-35b-a3b --edit-format whole --threads 1 --tries 2 \
  --exercises-dir polyglot-benchmark --read-model-settings /workspace/model-settings.yml
```

These are the commands of `avvio.sh` written out by hand; this short form has not been run as a whole.
The benchmark executes code written by a model: keep it in a container.

## Play the Kairos arm again

In the race `avvio.sh` ran the arm with these variables:

```sh
GARE=moe:kairos MODELLI=moe KAIROS_PARALLELI=3 KAIROS_RETE_IN_GARA=spenta \
KAIROS_GARA_FLAG="KAIROS_DEDALO_RIPRODUCI=1 KAIROS_STRADE_V2=1 KAIROS_DEMIURGO_SCRIVE_PROMPT=1 KAIROS_METODO_E5=1 KAIROS_PROFILO=locale"
```

It cannot be replayed exactly from here: it ran the private assistant of 19 November, and the bench calls that code, which is not public.
The network was off for the engine (`KAIROS_RETE_IN_GARA=spenta`).

What can be played is a new race with today's engine: start it with `KAIROS_OPENAI_SENZA_STRUMENTI=dedalo` before the same model, as `examples/aider/`
explains, and run the bare arm above with `OPENAI_API_BASE` set to the engine. That goes through Aider, which the November race did not, and I have not measured it.
