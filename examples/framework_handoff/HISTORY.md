# Native history and final-only exchanges

`uv run --frozen python run.py record --output requests.json` preserves the previous harness configuration (`--history native`).
`uv run --frozen python run.py record --history final --output requests-final.json` retains only user input and the actual final framework response after each completed turn. Current-turn delegation remains framework-owned; no prompt is laid out by this option. Agno and Kairos already kept closed exchanges; their inputs are unchanged.

Documented mechanisms, checked 2026-12-27:

- OpenAI Agents SDK, [manual conversation management](https://openai.github.io/openai-agents-python/running_agents/#manual-conversation-management): “You can manually manage conversation history”. `Runner.run(agent, input_list)` accepts the selected input items. We retain the user item and `result.final_output`; the native branch still uses `to_input_list()`. No handoff filter removes current-turn work.
- LangGraph supervisor, [message history management](https://github.com/langchain-ai/langgraph-supervisor-py#message-history-management): “Include only the final agent response:” followed by `output_mode="last_message"`. This controls worker output inside a turn; separately, each stateless `graph.invoke({"messages": ...})` starts from the retained request/final pairs, rather than the previous full result. No checkpointer retains hidden history.
- AutoGen, [resetting a team](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/teams.html#resetting-a-team): “This method will clear the team’s state, including all agents.” [Team.run API](https://microsoft.github.io/autogen/stable/reference/python/autogen_agentchat.teams.html#autogen_agentchat.teams.BaseGroupChat.run): “Can be a string, a single `BaseChatMessage`, or a list of `BaseChatMessage`.” Between turns we call `team.reset()`, then `team.run(task=[TextMessage(...), ...])`, retaining the actual writer TextMessage and user request. AutoGen builds role/name wrappers.
- Agno, [Team reference](https://docs.agno.com/reference/teams/team), `additional_input`: “A list of extra messages added after the system message and before the user message”. Existing Team/member input handling is retained in both modes.

# Server model (simulation, not a measurement)

`uv run --frozen python server_model.py simulate --input requests.json --copies 1` prints prompt, reused and recomputed token totals for every arm; repeat with `--copies 8`. N includes the active slot: N=1 disables prompt RAM. Each arm starts cold. As in M250 `opt.py`, 16 opaque output tokens mark the generated tail (they cannot match any input token); no generated output reuse is assumed, so these estimates can overstate recomputation when a server also reuses generated tool text. Copies are a model parameter, not a claim about a real server's settings.

The state transition is a cleaned port of `materiale/claude2_2312/M250_prove/srv.py`: user-message bookmarks and prompt-end minus four, RAM selection thresholds 0.5/0.25, bounded oldest-first prompt retention. Validation alone follows the saved run's continuous arm order and reconstructs missing generated tool continuations from observed `cache_n`; that is a calibrated regression check, not an independent prediction. The five known LangGraph differences are one token each.

The CPU tokenizer/template assets are the M250 copies of [Qwen/Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B/tree/main) (Apache-2.0); gzip is lossless. `--tokenizer` and `--template` accept other local assets, but the model was validated only on these. The model normalizes developer→system, null content, tool arguments and tool strict exactly as the M250 reconstruction. Assets and dependencies are included so simulation needs no model download, model server or GPU. Hashes below refer to uncompressed files.

- `tokenizer.json.gz`: SHA-256 `5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42`

- `chat_template.jinja`: SHA-256 `1b8361565cc35d47551d342214cff341c0f1a9685ce529c7ce31de0ed3616248`
