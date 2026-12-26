# opencode

[`opencode.json`](opencode.json) adds the engine as a provider named `kairos`.
Put it in your project root (or merge it into
`~/.config/opencode/opencode.json`), replace `my-model` in both places, then:

```sh
export KAIROS_OPENAI_API_KEY=choose-a-long-secret
opencode
```

`"timeout": false` turns off opencode's request timeout: with tools the engine
may think for minutes (it keeps the stream alive meanwhile).

## Known problem at this version

**The engine refuses opencode's requests.** opencode 1.19.6 puts a `$schema`
key at the top of every tool's parameter schema; the engine's tool validator
(`kairos/extensions/channels/openai_tools.py:validate_tools`) does not allow
that key and answers:

```json
{"error":{"message":"Unsupported function parameter schema","type":"invalid_request_error","code":"unsupported_request"}}
```

Observed on 23/12/2026: opencode 1.19.6, engine in front of the
[stub backend](../README.md). The same request captured from opencode, with
only the `$schema` keys removed, is accepted and streamed back, so that key is
the only blocker. Until the validator accepts `$schema`, opencode does not work
with the engine.

## Config format

opencode documents a newer `providers` / `package` / `settings` format, but
`opencode run` 1.19.6 ignores it ("Omitted native setting that cannot be
represented in V1" in its log) and never selects the model. This file uses the
`provider` / `npm` / `options` format, which opencode 1.19.6 loads and uses: it
reached the engine with it. The file validates against
`https://opencode.ai/config.json`.

Config verified, not run against a model.
