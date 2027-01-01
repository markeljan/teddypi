# TeddyPi

TeddyPi is an experimental from-scratch software stack for a Hiwonder TonyPi humanoid on a Raspberry Pi 5. Who lives in it is **Teddy**, a small mechanical companion in the spirit of the bear from *A.I. Artificial Intelligence*: calm, loyal, slightly weary ([soul.md](soul.md)). He listens and looks all the time, without a wake word, remembers what he is told, tries out new moves in a simulation of himself while nobody needs him, and keeps the ones that work.

`teddyd` owns the robot's body, sensors and camera; local reflexes and safety checks do not depend on a language model. On top of it a quick mind talks and moves (a live voice at ElevenLabs), a deep one works things out (Codex or Claude, on their subscriptions), and a memory keeps the days ([the mind](docs/MIND.md)). An optional [iPeripheral](https://github.com/markeljan/iPeripheral) iPhone app supplies additional sensing and a face.

```mermaid
flowchart LR
  Human(["his human"]) <--> Quick["the quick half<br/>a live voice: hears, talks, acts"]
  Quick -- think --> Deep["the deep half<br/>Codex or Claude: web, code, long work"]
  Deep -- answer --> Quick
  Engine["companion engine<br/>notices, wakes the voice, stops the body"] --> Quick
  Quick <--> Memory[("memory<br/>one SQLite file")]
  Deep <--> Memory
  Quick --> Body["teddyd<br/>body, camera, reflexes"]
  Deep --> MCP["teddypi-mcp<br/>127.0.0.1:8765/mcp"] --> Body
  Engine <--> Body
  Dreamer["dreamer and lab<br/>MuJoCo"] <--> Body
  Phone["iPhone / iPeripheral"] <--> Bridge["phone bridge"] <--> Body
  Local["offline fallback<br/>LFM3-Omni + Piper, off by default"] --> Body
```

Everyday motion uses [a few named tools](docs/MOTION_LAYER.md). `teddyd` plays [a move](docs/MOVES.md) only while its file carries the proof that exactly this content held up in simulation. Joint control (`play_frames`, `set_pose`) is available only from a separate, loopback-only learning server that runs when you start it (`teddypi-mcp-learning.service`, `127.0.0.1:8768`). Hardware acceptance remains supervised.

## Hardware

- Hiwonder TonyPi humanoid, servo controller, servos and IMU; Raspberry Pi 5 (the documented system uses 8 GB).
- Robot camera, microphone and speaker; a suitable power supply and battery.
- Optional iPhone with supported cameras and LiDAR for the companion bridge. Features depend on the device.

## Getting started

This is a hardware-specific, evolving system, not a turnkey distribution. Read [acceptance and safety](docs/ACCEPTANCE.md) and inspect the provisioning scripts before running them. The scripts assume Raspberry Pi OS Lite 64-bit, a `pi` user and a checkout at `/home/pi/teddypi`; they install packages, services and models and modify system configuration. Adapt these assumptions to your machine.

```sh
git clone https://github.com/markeljan/teddypi.git ~/teddypi
cd ~/teddypi
# Review provision/provision.sh and provision/systemd/ first.
sudo ./provision/provision.sh
```

Provisioning installs the Python dependencies, the simulator's model, Claude Code and Codex, builds `llama.cpp`, and downloads the models of the offline fallback. It also lets `pi` use `sudo` without a password, because he restarts his own programs and updates himself. Then tell him who pays for his thoughts, in `/home/pi/teddypi/.env` (from [.env.example](.env.example), `chmod 600`, never in Git):

```sh
# his voice: an ElevenLabs workspace with a voice called Teddy
ELEVENLABS_API_KEY=
# your Claude plan: `claude setup-token` on any computer makes this
CLAUDE_CODE_OAUTH_TOKEN=
# Google: quick looks through the camera
GEMINI_API_KEY=
```

ChatGPT comes through a Codex sign-in instead of a key, made on his page `/accounts` or with `teddy login codex` ([the brain](docs/BRAIN.md)). A Google AI plan comes the same way through Antigravity (`teddy login antigravity`), and AI Ultra, as long as Google's trial lasts, through Pi for coding (`teddy login pi`). A key that costs money by the word, like Google's, he uses only within the free monthly credit you tell him of: `teddy credit gemini 10`. Everything is optional: each job has a list of models, the first one that works does it, and `teddy models` shows which that is and what is missing. [Which model does what, and why](docs/MIND.md#which-model-does-which-job).

A newer version later: tell him "update yourself", or run `tools/update.sh` on the robot. It checks every part of him at the end and says how to go back.

All that he remembers and has learned lies on his SD card alone. "Save a copy of him" at the bottom of his page, opened on a computer with the address that `teddypi-lab link` prints, gives it to you as one file, without passwords, keys and sign-ins (its `READ ME.txt` says which these were). After the steps above on a new card, `tools/put_back.sh FILE` gives it back to him.

### RoboHarness Streamable HTTP MCP

Teddy's own brain connects to `teddypi-mcp.service` (`http://127.0.0.1:8765/mcp`), which offers the everyday tools only. External harnesses such as **RoboHarness** also need joint control and the simulator (`play_frames`, `simulate_motion`). Those are on a second server that never starts by itself:

```sh
sudo systemctl start teddypi-mcp-learning        # on the robot: http://127.0.0.1:8768/mcp
ssh -L 8765:127.0.0.1:8768 pi@teddypi.local      # on a laptop: RoboHarness finds it at its default address
```

Both listen on loopback only, and the learning server refuses any other address.

### Motion Lab dashboard (sim-first self-made moves)

```sh
uv sync --extra lab --extra simulation && uv run teddypi-sim install
uv run teddypi-lab serve            # http://127.0.0.1:8770; on the Pi: teddypi-lab.service, for the home network
uv run teddypi-lab link             # on the Pi: the address of the live page, with its key, and a code for your phone
```

`/live` shows what he imagines beside what he does, his cameras, and every move to try, on a phone or a computer. "Steer him"
lets a thumb lead him through the room, and shows what he sees meanwhile.

Calibrate every servo against MuJoCo, chat with Claude by text, image or voice, design moves in joint space,
simulate them, run them on Teddy only after the simulation gate passes, refine them numerically and save them.
Teddy's voice brain gets the same lab through MCP (`lab_try`, `lab_save`, `lab_run`). See
[docs/MOTION_LAB.md](docs/MOTION_LAB.md). MuJoCo's own viewer shows the bare body model, to pull at it and look inside:

```sh
uv run mujoco-studio --gfx web --private ~/.local/share/teddypi/simulation/PAB47-TonyPi/model/scene.xml
```

### Moves

Teddy's own moves are in `data/moves`, Hiwonder's 116 official ones in `data/original` (MIT, Copyright (c) 2026 Hiwonder); [moves](docs/MOVES.md) says what works. The recordings on your own Hiwonder image or SD card can be imported as well, outside Git: [factory motions](docs/FACTORY_MOTIONS.md).

## Safety

Keep a person at the robot and a clear, padded area during testing. Use the stop controls, secure the robot against falls, watch battery and servo temperatures, and test unfamiliar motions in simulation before hardware. `teddyd` owns the hardware; avoid competing processes and never assume a model or simulation guarantees physical safety. See [body learning](docs/BODY_LEARNING.md), [simulation](docs/MOTION_LAB.md) and [acceptance](docs/ACCEPTANCE.md).

## Models and documentation

[The mind](docs/MIND.md) says which cloud model does which job, how the memory works and what both were measured against. [Models and benchmarks](docs/MODELS.md) describes the local LFM3-Omni-2B offline fallback setup and alternatives. Before downloading, review and accept [each model's terms](THIRD_PARTY.md). LFM3-Omni-2B and LFM3-1.7B use Liquid's LFM Open License v1.0 with a US$10 million annual-revenue commercial-use threshold. Piper's runtime is GPL-3.0-or-later; the configured Lessac voice's card points to research-only dataset terms, so unrestricted/commercial weight rights remain unresolved. The two configured sherpa-onnx models identify Apache-2.0 terms separately from the Apache-2.0 runtime. No weights are distributed here. [Brain](docs/BRAIN.md), [Companion](docs/COMPANION.md) (how he notices without a wake word), [Cortex](docs/CORTEX.md) (experimental brain-region harness: Thousand-Brains columns, cerebellar forward models, basal ganglia, global workspace; `teddypi-cortex`), [GPT-Live](docs/GPT_LIVE.md), [body experiments](docs/BODY_EXPERIMENTS.md), and the [roadmap](docs/ROADMAP.md) describe implementation and outstanding work. Robot behavior, reliable walking, fall recovery and autonomy remain active areas of testing.

The previous harness experiments remain on `deprecated/harness-own` (custom Claude SDK loop), `deprecated/harness-hermes` (Hermes Agent) and `deprecated/harness-pi` (pi agent). See the [archived bake-off](docs/archive/HARNESS_BAKEOFF.md).

## License

Project-authored material is MIT licensed; see [LICENSE](LICENSE). Hiwonder's official moves in `data/original` carry Hiwonder's own MIT notice. Other user-imported Hiwonder frames are outside Git, are not redistributed and are not covered by that grant. Third-party software and models have their own licenses, including the optional GPL Piper integration and model-use restrictions. See [THIRD_PARTY.md](THIRD_PARTY.md) before use or redistribution; the MIT grant is not a license for a combined binary or downloaded model.
