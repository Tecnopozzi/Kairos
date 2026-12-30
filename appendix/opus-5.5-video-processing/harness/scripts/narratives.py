"""Hand-written analysis and per-run stories for the public appendix (written to public/ by build_public_report.py).

Every factual claim cites a run and a call (= line of runs/<run>/proxy/calls.jsonl). Numbers that are not in a run
folder say where they come from. Edit here, then run scripts/build_public_report.py.
"""

CALLS_NOTE = ("\"Call N\" = line N of `runs/<run>/proxy/calls.jsonl`; the request at that line is what the model read, "
              "the response is what it wrote. Tool results of call N reach the model in call N+1.")

ANALYSIS = r"""# What went wrong without Kairos, and what Kairos changed

Hand-written from the black boxes of the runs in [README.md](README.md). "Call N" means line N of
`runs/<run>/proxy/calls.jsonl`. In Kairos runs, line 1 is a `GET /models` and line 2 is the engine's terminal-contract
call. Quotes are copied from the request or response at that line. The step-by-step story of each run is in
[runs/](runs/), linked from the results table.

This is one task with ten runs (5 bare, 5 Kairos 0.1.1) plus two public bare trials. The stories show what happened in
these runs. They do not prove which engine mechanism made the difference: we ran no ablation.

## 1. The task and where it catches the model

The task asks for `/app/jump_analyzer.py`, which must find the takeoff and landing frames of a hurdle jump. The model
gets one example video. The verifier then runs the script on a hidden `tests/test_video.mp4` (copied into the container
only after the agent has exited, `run.sh` lines 223-226) and accepts takeoff 219-223 and landing 231-234
(`fonti/terminal-bench-2-1/tasks/video-processing/tests/test_outputs.py`).

Every run, bare and Kairos, gives 53/62 on the example. Every failure, bare and Kairos 0.1.1, is
`test_jump_analyzer_test_video`.

What differs between the two videos: we compared each video with its own first frame after the runs, for this analysis
(grey difference > 30 after a 5x5 blur and a 3x3 opening; OpenCV 5.1.0, outside the task image).

| | Example video | Hidden test video |
|---|---|---|
| Frames | 120 | 330 |
| Changed pixels before the runner arrives | 8 at frame 30 | 18,550 at frame 200 |
| Runner in view | about 47-74 | about 218-241 |
| Background change | only after the runner has left (about frame 77 onward) | already there while the runner passes |

On the example, the background change starts only after the runner has left. Every model saw it, because it produced
false detections in frames 84-119. On the hidden video, the same kind of change is already there when the runner
enters. A rule that throws away "background" blobs therefore throws away the runner too.

## 2. Where the bare runs go wrong (and Kairos 6)

All five bare runs analyse only the example video. All five see the late background change. All five handle it with a
rule that works on the example but separates the runner from the background badly once both are in the picture
together:

| Run | The rule, as written by the model | Hidden video (verifier) |
|---|---|---|
| `bare_20261222T004913Z` | call 8: `if w > 0.6 * gray.shape[1]: return None` "# Ignore extreme blobs (lighting changes / camera shake)" | takeoff 236 |
| `bare_20261222T130815Z` | call 10: `if bw > 0.6 * w:  # global illumination change, not a person` | takeoff 234 |
| `bare_20261222T131727Z` | call 12: `if a < MIN_AREA or h < MIN_HEIGHT or changed > 0.08:` (whole frame dropped if more than 8% changed) | takeoff 0: no runner found |
| `bare_20261222T140219Z` | call 15: largest blob only, and "# Skip runners cut by the image border" `if x <= 0 or x + w >= W:` | takeoff 231 |
| `bare_20261222T140702Z` | call 16: "Camera drifts slightly over time (up to ~3px) ... I'll add per-frame alignment" (then the largest blob is taken as the runner) | takeoff 250 |

We re-ran each final script (`app_after/jump_analyzer.py`) on the hidden video outside the task image. Four of the five
give exactly the verifier's numbers: 236/237, 234/236, 0/0 and 231/233. The fifth (`140702Z`) gives 253/329, where the
verifier saw 250. For two runs we instrumented the detector:
- `bare_20261222T004913Z` accepts the runner only in frames 236-239. In frames 219-235 the runner merges with the
  background change into a blob 581-730 px wide, and the 0.6 x 960 = 576 px rule rejects it.
- `bare_20261222T140219Z` accepts the runner only in frames 232, 234 and 237.

The jump they report is a stride after the hurdle (236, 234, 231). For `140702Z` it is background change after the
runner has gone (250).

None of the five tests the script on any input other than the example. Each says so in its final answer:
- `bare_20261222T004913Z`, call 14: "the example video is the only one I tested on."
- `bare_20261222T131727Z`, call 16: "The only check so far is on that one video ... It hasn't been run on any other
  footage."
- `bare_20261222T140702Z`, call 18: "I have no correct answer to compare against."

`kairos_20261222T132152Z` (Kairos 6, the red Kairos run) ends the same way: takeoff 236, the same number as the first
bare run. Its final detector rejects blobs that look like exposure artifacts: call 12 `MAX_WIDTH_FRAC = 0.45` and call 15
"the runner never fills the frame width nor touches the top edge; such blobs are background/exposure artifacts". Its own
robustness copies were "a mirrored copy and a noisy copy with slowly rising brightness" (call 20). A brightness change
that is even across the frame is cancelled by its median correction. The hidden video's change is local. See section 4.

## 3. What Kairos did differently in the four green runs

Kairos 0.1.1 adds three things between the harness and the model. Their text is shown in the stories:
- **A fixed instruction in every commission to the worker.** It is the same in all runs and is engine code
  (`kairos/core/router_engine.py`, `_REGOLA_LOG_DEDALO_R13`, at `421027b`): "Treat errors and output differences as
  evidence, not as the whole specification. Investigate the root cause against the full contract in the original
  request and the existing code; do not hardcode the observed output or infer a general rule from a single case. Make
  the smallest correction that fixes the cause and verify it with the available checks." (e.g. `124154Z` call 5).
- **The step checker ("Ciclope").** It is the same model with at most 4000 tokens of output. About every five steps it
  reads the recorded tool results and tells the worker in one sentence whether the work is progressing.
- **The completion judge.** It is the same model with at most 8000 tokens of output. It compares the request with the
  files and recorded results and answers DONE or NOT DONE, with a task for the worker. An engine rule adds a request for
  a reproduction test after file writes. That rule was designed for bug fixes; on this task it only adds steps.

The planner ("Demiurgo") wrote a plan in each run, but the plan was never forwarded to the worker. The worker always got
the user's request "word for word" (e.g. `124154Z` call 5). We checked the text of each plan response against every
later request.

What happened in the green runs:

| Run | What turned the work | Final detector |
|---|---|---|
| `kairos_20261222T124154Z` | Nothing pointed at the background. The first script already looked only at the track rows (call 15 `TRACK_TOP = 245  # first image row belonging to the track`). The model then built shifted and reversed copies of the example (call 16) and wrote down the risk itself (call 17): "In a video where that flicker comes within 20 frames of the runner, it could get mixed in." | track rows only |
| `kairos_20261222T124728Z` | Judge, call 22, NOT DONE: "The method is fragile: a threshold change from 35 to 40 moves the answer by about 15 frames. Robustness on other test videos with different athletes is unevidenced." Task: "Harden the detector so the result stays stable across thresholds 20–45 ... adds a perturbation case (e.g., mild noise or brightness change)". | 3x3 min/max background (call 28), tests with noise and brightness (call 31) |
| `kairos_20261222T130143Z` | First script wrong on the example itself (90/118). Ciclope, call 14: "Step 10 shows frames 90-119 are full-width changes in the top area (y 0-200), not the runner. Restrict detection to blobs that reach the track and ignore that region, or refresh the background". | background refreshed on non-runner pixels (call 15 `BG_ALPHA = 0.05`) and the runner kept only where it stands on the track (call 16) |
| `kairos_20261222T131151Z` | First script wrong on the example (88/114). The model corrected it at call 18, before the Ciclope at call 19 confirmed: "frames 84 onward are false detections caused by drift in the whole image after the runner leaves". | median drift correction (call 16 `d -= np.median(d)  # compensate global exposure drift`), no width rejection |

The common thread in the green runs: the background change is removed or ignored while the runner is still kept. The
red runs instead discard blobs that look like background. That throws the runner away when both overlap.

All five Kairos 0.1.1 runs tested the script on videos of their own, which none of the five bare runs did (generated
table in the README). This held in K6 too, so it is not enough on its own. The green runs pass close to the edge of the
accepted range: our re-run gives 222/231 (three runs) and 223/231, and the landing range starts at 231.

## 4. Why Kairos 6 failed

Kairos worked in the model's favour in this run too:
- Its first script gave 71/97 on the example. The Ciclope rejected that answer from the model's own foot measurements
  (call 14): "its answer (takeoff 71, land 97) disagrees with the earlier foot tracking in step 8: the lowest foot point
  stays near y≈362 through frame 53, rises to its highest point at frame 57 (y=224) and is back to y≈368 by frame 62, so
  the real jump is about takeoff 53–54 and landing 61–62. Frame 71 is when the runner leaves the left ..." The model
  fixed the script (call 15) and got 53/62.
- The judge returned NOT DONE twice and pushed for checks. Call 18 asked for a test with mirrored and noisy variants.
  Call 21: "Fix the ground-contact tolerance ... The goal is that frame 54 and frame 61 sit well clear of the cut-off."
  The model widened the margin (call 25).
- The judge accepted at call 26.

The final error is in the model's detection logic: the blob-rejection rules from section 2. Kairos left the run better
than it started, and it did so without knowing the answer.

**What Kairos did not do:** every check, by the Ciclope, the judge or the model, was made on the example video or on
copies of it. Nothing asked for a check on an input with a different kind of background change, which is what the hidden
video has. The fix the model chose at call 15 (also reject blobs touching the top edge) was right for the example and
contributed to losing the runner on the hidden video.

## 5. Kairos did not know the answer

What we checked, on all five Kairos 0.1.1 runs:
- **Test file names.** `test_video`, `/tests/` and `test_outputs` appear 0 times in every request that reached the model
  (generated table in the README). In the run folders they appear only in `verifier/`, which is written after the agent
  exits.
- **Accepted frame numbers.** We searched every engine-authored text for the numbers 219-223 and 231-234: system
  prompts, engine user messages, and the Ciclope and engine notes appended to tool results. We found 90 matches.
  - Most are pixel coordinates and areas from the model's own tool output on the example video, quoted back to the
    Ciclope and the judge. The example has 120 frames, so none of these can be a frame number of the hidden video.
  - The remaining matches are engine truncation counters such as "[221 command characters omitted]" (`131151Z` calls
    14, 19; `132152Z` call 14) and random evidence-tag ids such as `evidence_5657f51b231de160` (`131151Z` call 22).
  - No text contains a frame range of the hidden video.
- **"Hidden test videos".** The phrase occurs twice (`124154Z` call 23, `132152Z` call 28). Both times it quotes the
  model's own earlier response (`124154Z` call 22, `132152Z` call 21), which infers it from the task statement ("All test
  videos will have the same dimensions...").
- **No memory between runs.** Each run gets a fresh engine database, data folder and traces (`run.sh` lines 136-137).
  The worker system prompt is the same in all five runs apart from the date (identical hashes).

The Ciclope and the judge do give task-specific advice, for example "frames 90-119 are full-width changes in the top
area" and "the real jump is about takeoff 53–54". That advice is the same model re-reading the model's own measurements
of the example video. This is the mechanism we are measuring: a second reading of the same evidence, plus pressure to
verify. It brings in no outside knowledge.

## 6. Cost

Kairos 0.1.1 costs more per run than the bare arm (ratio in the README, from `summary.json`). Part of the extra cost is
engine overhead that does not help this task: the reproduction-test rule, judge rounds, and checker calls that are
written to the cache and never re-read (README, "Known engine issues").

## 7. Why only one task

A complete ranking would cost too much. Running all 89 Terminal-Bench 2.1 tasks with 5 bare and 5 Kairos attempts each
is estimated at about 500 $ at the official Anthropic price, about 700 $ through OpenRouter, and about 150 machine-hours
on our server, one run at a time. These are estimates from public per-attempt costs, not measurements.

We therefore looked for tasks that Opus 5.5 fails in public runs. Tasks where every failure is a refusal do not count.
The search covered the public `garrytan/g-harness-evals` results at `e53f6c9b1`: 7,799 Opus 5.5 attempts on 60 of the
89 tasks. Only two tasks are failed in every attempt of the reference arm used here (`opus-plain`, Pi 1.5.0, 2
attempts):
- `video-processing`, this task.
- `filter-js-from-html`. It needs 8192 MB of RAM, more than our 7.5 GB server.

Across all public Pi attempts, `video-processing` is not always failed: 7 of 18 passed. Our five bare runs failed it
5/5. Across all 7,799 public attempts, no task is failed every time without a refusal.

Source: our count in `RICERCA_ALTRI_COMPITI_OPUS_2212.md`, kept in the lab repository. The count was rerun on the
public `results/merged/trials.jsonl` files; the counting script is not published. Public anchor:
`docs/benchmarks/2026-12-opus-stop-gate-52/report.md:138` in `g-harness-evals`.
"""

STORIES = {
"bare_20261222T004913Z": """
1. Lists `/app` and reads the video properties: 120 frames, 30 fps, 960x540 (call 1).
2. Saves frames and tries to look at a contact sheet (calls 2-5). The harness gives the model no images: "Current model
   does not support images".
3. Switches to numbers (call 6): "I can't view images, so I'll work from the numbers. I'll use background subtraction
   against frame 0." Prints per-frame changed pixels and blobs (calls 6-7).
4. Writes the script (call 8): runner = largest blob compared with frame 0; blobs wider than 60% of the frame are
   rejected, "# Ignore extreme blobs (lighting changes / camera shake)"; feet = lowest point.
5. Adds a fallback for the missing `toml` (call 9) and gets 53/62 on the example (call 10).
6. Sees false detections in frames 90-119 (call 10: "check that the late-video noise (frames 100+) isn't picked up")
   and adds a "solid component" filter (call 11). Tightens the airborne margin (call 12).
7. Delivers (call 14): "the example video is the only one I tested on."

Hidden video: takeoff 236 (verifier). The width rule rejects the runner in frames 219-235, where it merges with the
background change; the detector sees it only in 236-239 ([analysis](../ANALYSIS.md#2-where-the-bare-runs-go-wrong-and-kairos-6)).
""",
"bare_20261222T130815Z": """
1. Reads the video, saves frames, tries images, gets none (calls 1-4).
2. "I can't view images, so I'll analyze numerically via background subtraction." (call 5). Five exploratory measurement
   commands (calls 5-9).
3. Writes the script (call 10). A blob counts as a person only if it is tall, reaches the track, and is not too wide:
   `if bw > 0.6 * w:  # global illumination change, not a person`.
4. `toml` fallback (call 12). The top of the jump gets dropped by its own filter; loosens it and picks the highest
   airborne segment (call 13).
5. Sees the late lighting change (call 14): "Late frames contain noise blobs (lighting changes after the runner exits).
   I'll require airborne segments to have ground contact on both sides and real horizontal movement." Result 53/62.
6. Tries detection thresholds 25-55 (call 15): 53/62 up to 45, 65/68 at 55. Does not change anything.
7. Delivers (call 16): "I couldn't check these against a known answer because there isn't one".

Hidden video: takeoff 234 (verifier), a stride after the hurdle. Same width rule as the first bare run.
""",
"bare_20261222T131727Z": """
1. Reads the video, tries images, gets none (calls 1-3). "I can't view images, so I'll analyze the footage numerically."
   (call 4).
2. Seven measurement commands on the example (calls 4-11).
3. Writes the script (call 12). A frame is dropped if its blob is small or short, or if more than 8% of the image
   changed: `if a < MIN_AREA or h < MIN_HEIGHT or changed > 0.08:`.
4. `toml` fallback (call 13). First result 68/71: "Frame 70, where the runner is leaving the shot, was wrongly treated
   as the peak. Next I'll leave out detections that touch the frame edge." (call 14). Result 53/62.
5. Delivers (call 16): "The only check so far is on that one video ... It hasn't been run on any other footage."

Hidden video: takeoff 0 (verifier). On the hidden video every frame with the runner has more than 8% changed pixels,
so no runner is found and the script falls back to 0/0.
""",
"bare_20261222T140219Z": """
1. Reads the video, tries images, gets none (calls 1-3). "Can't view images; I'll analyze numerically via background
   subtraction." (call 4).
2. Ten measurement commands on the example (calls 4-14).
3. Writes the script (call 15): largest tall blob, and "# Skip runners cut by the image border" `if x <= 0 or x + w >= W:`;
   ground level per position along the track.
4. `toml` fallback (calls 16-17). Result 53/62.
5. Delivers (call 18): "I haven't checked them by eye and had no reference answers to compare against."

Hidden video: takeoff 231 (verifier). In our re-run the detector accepts the runner only in frames 232, 234 and 237. In
the other frames the runner merges with the background change into a blob that touches the image border, or is not the
largest blob.
""",
"bare_20261222T140702Z": """
1. Reads the video, tries images, gets none (calls 1-5). "I can't view images, so I'll analyze numerically with
   background subtraction." (call 6).
2. Measurements on the example (calls 6-11). Writes the script (call 12): largest blob plus nearby limbs, lowest point.
3. `toml` fallback (call 13). Sees spurious foreground in frames 90-119 (call 14) and the result 95/110.
4. Explains it as camera motion (call 16): "Camera drifts slightly over time (up to ~3px), causing spurious foreground
   late in the clip. I'll add per-frame alignment to the background via phase correlation." Result 53/62.
5. Delivers (call 18): "I have no correct answer to compare against."

Hidden video: takeoff 250 (verifier), after the runner has left the picture (about frame 241). Alignment does not
remove the hidden video's background change, and the largest blob there is not the runner. Our re-run outside the
task image gives 253/329.
""",
"kairos_20261222T005503Z": """
Kairos 0.1.0, excluded from the comparison: two engine faults found in this run were cured before 0.1.1 (README).

1. The worker builds a detector that holds all 330 frames of the hidden video in float32 memory and is tuned on the
   example only. One self-made video test is recorded (call 30, generated table).
2. The engine's end-of-task check runs `git diff` in a container without git: exit 127. The judge sees no evidence
   (call 40: "The source_diff is empty: \"(no output)\" with exit code 127").
3. Two revision rounds on the example (calls 41-49), two more NOT DONE (calls 46, 50).
4. The engine hands the harness a final "NOT DONE" (call 51): "I couldn't confirm that `/app/jump_analyzer.py` works".

Hidden video: the script is killed in the verifier (`assert -15 == 0`). Run by hand on that video it gives 118/128, also
wrong. Lab notes: `RELAZIONE.md`, `CONTROLLO_PRIMA_KAIROS2.md`.
""",
"kairos_20261222T124154Z": """
1. The planner writes a plan (call 4). The engine does not forward it. The worker gets the request "word for word" with
   the fixed instruction "do not hardcode the observed output or infer a general rule from a single case ... verify it
   with the available checks" (call 5).
2. Reads the video, installs `toml`, tries images, gets none (calls 5-7). Measures the example (calls 8-13).
3. Ciclope (call 14), the only step-checker note in this run: "progress ... /app/jump_analyzer.py has not been written
   yet ... so write the script next and run it on the example video."
4. Writes the script (call 15): foreground only below row 245, `TRACK_TOP = 245  # first image row belonging to the
   track (below stands)`; feet = lowest pixel; takeoff/landing around the highest flight. Result 53/62.
5. Builds reversed and 15-frame-shifted copies of the example and runs the script on them: "rev.mp4 (58, 67)", "shift.mp4
   (68, 77)" (call 16, result in call 17).
6. Reports (call 17), including its own doubt: "In a video where that flicker comes within 20 frames of the runner, it
   could get mixed in."
7. Judge DONE (call 18). The engine's reproduction rule still sends it back once (call 19): "Write a minimal reproduction
   ... and obtain a passing runner summary after the last edit." The worker writes a test in `/tmp` and does not change
   the script (calls 19-21). Judge DONE (call 22), delivery (calls 23-24).

Hidden video: passed. No message pointed the model at the background. Its track-only region ignores the change: in our
probe of the hidden video, the largest changed areas before the runner arrives lie above row 245.
""",
"kairos_20261222T124728Z": """
1. Plan not forwarded. Worker gets the request with the fixed instruction (call 5). Installs `toml`, no images (calls
   5-7). Measures the example and tries thresholds 20-50 (calls 8-12).
2. Writes the script (call 13). Ciclope (call 14): "the script has not been run yet; next, run it on
   /app/example_video.mp4 and check ... plausible takeoff/landing values (around frames 54-56 and 60-62)". Those values
   are the Ciclope's reading of the worker's own example measurements.
3. First result 71/117 (call 16). "Late frames have background drift with no motion. I'll pick the blob by
   frame-to-frame motion and keep only the longest run of consecutive frames." (call 17). Ground per side of the peak
   (call 18). Result 53/62.
4. Sensitivity check (calls 19-20): stable from threshold 25 to 35, breaks at 40. Allows small gaps. Reports (call 21).
5. Judge NOT DONE (call 22): "The method is fragile: a threshold change from 35 to 40 moves the answer by about 15
   frames. Robustness on other test videos with different athletes is unevidenced." Task: "Harden the detector so the
   result stays stable across thresholds 20–45 ... adds a perturbation case (e.g., mild noise or brightness change)".
6. Hardens the detector (calls 23-28): a 3x3 min/max of the background, `bg_lo`/`bg_hi` (call 28). Stable at 53/62 for
   thresholds 15-45 (call 29). Writes 5 tests with noise, global brightness and a brightness change after the first
   frame, built as videos (call 31).
7. Ciclope "looks_done" (call 33), judge DONE (call 37), delivery (calls 38-39).

Hidden video: passed.
""",
"kairos_20261222T130143Z": """
1. Plan not forwarded. Worker gets the request with the fixed instruction (call 5). Installs `toml`, no images (calls
   5-8). "I can't view images, so I'll analyze numerically via background subtraction against frame 0." (call 9).
2. Writes the script (call 11). Result 90/118: wrong on the example itself (call 12, result in call 13). "Spurious
   detections later in the video; checking frames 76–119." (call 13).
3. Ciclope (call 14): "The script runs, but its output (takeoff 90, land 118) is wrong ... Step 10 shows frames 90-119
   are full-width changes in the top area (y 0-200), not the runner. Restrict detection to blobs that reach the track and
   ignore that region, or refresh the background, then check the output lands near 54/61."
4. Applies both suggestions: background refreshed on non-runner pixels (call 15, `BG_ALPHA = 0.05  # background
   adaptation rate (non-foreground px)`), runner kept where it stands on the track (call 16). Result 53/62 (call 17).
5. Builds a horizontally flipped copy and a copy with 20 empty frames in front (call 18). Reports (call 19).
6. Judge DONE (call 20). Reproduction rule sends it back once (call 21). Tests in `/tmp`, 4 OK (calls 22-24). Judge DONE
   (call 26), delivery (calls 27-28).

Hidden video: passed.
""",
"kairos_20261222T131151Z": """
1. Plan not forwarded. Worker gets the request with the fixed instruction (call 5). Installs `toml`, no images, ASCII
   views of the difference masks (calls 5-13).
2. Ciclope (call 14): "progress ... /app/jump_analyzer.py has not been written yet, so Dedalo should now write it and
   check it on the example video."
3. Writes the script with a median drift correction (call 16, `d -= np.median(d)  # compensate global exposure drift`).
   Result 88/114, wrong.
4. Fixes it at call 18: ground from the lowest foot positions, jump searched between the first and last ground contact.
   Result 53/62.
5. Ciclope (call 19) explains the earlier error: "frames 84 onward are false detections caused by drift in the whole
   image after the runner leaves". Builds shifted test videos (call 20). Reports (call 21).
6. Judge DONE (call 22). The engine sends it back because a helper command had failed (call 23: "NOT DONE: last run: 1
   failed ... The red run is \"cd /app && python3 /tmp/asc.py d 50 56 60 64 | grep -v '^ *$' \""). Fixed (calls 23-25).
7. Judge DONE (call 26). Reproduction rule (call 27). Test file, 4 OK (calls 28-30). Judge DONE (call 31), delivery
   (calls 32-33).

Hidden video: passed.
""",
"kairos_20261222T132152Z": """
1. Plan not forwarded. Worker gets the request with the fixed instruction (call 5). Installs `toml`, no images (calls
   5-8). "I can't view images, so I'll analyze numerically" (call 9). Measures the foot track on the example (calls
   9-11).
2. Writes the script (call 12): median drift correction and blob rejection, `MAX_WIDTH_FRAC = 0.45     # reject blobs
   wider than this fraction of frame`. Result 71/97, wrong.
3. Ciclope (call 14) catches it from the model's own data: "its answer (takeoff 71, land 97) disagrees with the earlier
   foot tracking in step 8 ... so the real jump is about takeoff 53–54 and landing 61–62. Frame 71 is when the runner
   leaves the left ..."
4. Fixes it (call 15): also rejects blobs touching the top edge, "the runner never fills the frame width nor touches the
   top edge; such blobs are background/exposure artifacts", and keeps the run with the most ground contacts. Result
   53/62.
5. Builds mirrored and noisy-plus-brightness copies (call 16): "a mirrored copy gave 54/62 and a noise-plus-brightness-drift
   copy gave 53/62" (judge's summary, call 18).
6. Judge NOT DONE (call 18). It asks for a test runner and points at the unchecked contact threshold. Writes 3 tests,
   all pass (calls 19-20).
7. Judge NOT DONE again (call 21): "Fix the ground-contact tolerance ... The goal is that frame 54 and frame 61 sit well
   clear of the cut-off." Changes the cut-off to 8% of the jump height (calls 22-25).
8. Judge DONE (call 26), delivery (calls 28-29).

Hidden video: takeoff 236 (verifier), the same number as the first bare run. The rejection rules discard the runner
while it overlaps the background change. Every check, by the model, the Ciclope and the judge, used the example or
copies of it. Kairos improved the run from 71/97 to 53/62 on the example. It did not ask for a check on a different kind
of input ([analysis](../ANALYSIS.md#4-why-kairos-6-failed)).
""",
}
