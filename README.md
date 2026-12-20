# Image Handoffs

![A Markdown brief becomes an archived master and two PNG exports, a wide cover and square trail illustration.](docs/overview.svg)

Write a brief once. Hand each prompt to an image generator, keep the original PNG untouched, and export a clean crop for your project.

## Try the planner

Use Python 3.10+ on macOS or Linux. Planning needs only the standard library. It prints one JSON object per slot without contacting a provider or writing files.

```sh
python3 -I handoff.py plan examples/coast.md
```

The [coastal guide brief](examples/coast.md) pairs a wide cover with a square trail detail. A designer can review the Markdown, while a batch tool consumes the JSON lines. Only the single fenced `handoff` block enters the plan. Include palette and composition in each prompt if the generator needs them.

## Import approved images

Install Pillow into a virtual environment. Choose folders you control on a filesystem that supports hard links. The example keeps originals outside the checkout.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install --upgrade Pillow
mkdir -p ../inbox ../originals assets
# Place cover.png and trail.png in ../inbox before importing.
python3 -I handoff.py import examples/coast.md \
  --inbox ../inbox --archive ../originals --output assets
```

| Slot | Original bytes | Project copy |
| --- | --- | --- |
| Cover | `../originals/coast-v1/cover.png` | `assets/coast-v1/cover.png` · 1440 × 810 |
| Trail | `../originals/coast-v1/trail.png` | `assets/coast-v1/trail.png` · 480 × 480 |

The export applies orientation, center-crops to fit, resamples with Lanczos and compresses the PNG without carrying over embedded metadata. A small source may be enlarged. Review the crop and colors, especially for color-managed artwork. Keep backups of your originals.

Each completed slot prints the two SHA-256 checksums. Existing files block replacement. Completed files survive a later failure. If the original made it to disk but the export failed, recover that slot without another generation.

```sh
python3 -I handoff.py export examples/coast.md \
  --archive ../originals --output assets --slot trail
```

## Connect a generator

You can pass the plan to an external service yourself or supply a trusted executable. No provider or API key comes bundled. The optional adapter runs once per selected slot, receives one UTF-8 JSON request on standard input, and must return only PNG bytes on standard output with exit code zero. It chooses the model and handles provider authentication. The CLI suppresses adapter stderr and sets a five-minute timeout per invocation.

```sh
# This can incur charges. Review the prompt, adapter and provider pricing first.
python3 -I handoff.py generate examples/coast.md --slot cover \
  --archive ../originals --output assets \
  --adapter /absolute/path/to/your-adapter --allow-spend
```

The adapter runs with your account's permissions and environment. It can transmit data, write files and spend credits. A timeout may leave a remote job running. Check your provider before retrying. Never let the brief choose an executable.

## Boundaries

- A brief holds 1–32 slots, up to 256 KiB total. Use lowercase names starting with a letter, followed by letters, numbers or hyphens, up to 63 characters. Choose a new batch name for each revision.
- Each prompt holds up to 4,000 characters. Each export dimension is an integer from 1 to 4,096. Inputs must be single PNGs up to 32 MiB and 24 megapixels.
- Use trusted, stable directories. The CLI rejects symlinked batch folders and existing destinations. It assumes no other process swaps directories during a run. Keep the archive outside Git yourself.
- Originals may contain private metadata. Inspect public copies for visible sensitive content too.

## Use with an agent

Read the [portable skill](skills/image-handoffs/SKILL.md) or copy that skill folder into your agent's skills directory. Point the agent to this checkout for the CLI and example.

Run `python3 -I -B test_handoff.py` with Pillow installed. The tests use tiny local fixtures and an offline adapter.
