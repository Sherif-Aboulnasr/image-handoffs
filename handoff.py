"""Convert a reviewed Markdown brief into requests, original PNGs and project assets."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

MAX_FILE = 32 * 1024 * 1024
MAX_PIXELS = 24_000_000


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    record = dict(pairs)
    require(len(record) == len(pairs), "duplicate JSON field")
    return record


def slug(value):
    return (isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,62}", value)
            and not re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", value))


def read_bytes(path, limit):
    require(not path.is_symlink() and path.is_file(), f"expected a regular file at {path}")
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    require(0 < len(raw) <= limit, f"invalid file size for {path.name}")
    return raw


def requests(brief):
    text = read_bytes(brief, 256 * 1024).decode("utf-8")
    blocks = re.findall(r"^\x60{3}handoff\n(.*?)^\x60{3}[ \t]*\r?$", text.replace("\r\n", "\n"), re.M | re.S)
    require(len(blocks) == 1, "expected one fenced handoff block")
    data = json.loads(blocks[0], object_pairs_hook=unique)
    require(type(data) is dict and set(data) == {"batch", "slots"}, "expected batch and slots")
    require(slug(data["batch"]), "invalid batch name")
    slots = data["slots"]
    require(type(slots) is list and 1 <= len(slots) <= 32, "expected 1 to 32 slots")
    seen = set()
    for slot in slots:
        require(type(slot) is dict and set(slot) == {"name", "width", "height", "prompt"},
                "expected name, width, height and prompt")
        name = slot["name"]
        require(slug(name) and name not in seen, "invalid or repeated slot name")
        seen.add(name)
        for key in ("width", "height"):
            require(type(slot[key]) is int and 1 <= slot[key] <= 4096, "invalid dimensions")
        prompt = slot["prompt"]
        require(isinstance(prompt, str) and prompt.strip() and len(prompt) <= 4000,
                "expected a prompt up to 4000 characters")
    return [dict(batch=data["batch"], **slot) for slot in slots]


def directory(path):
    require(path.is_dir() and not path.is_symlink(), f"choose an existing directory: {path}")
    return path.resolve(strict=True)


def destination(root, slot):
    folder = root / slot["batch"]
    require(not folder.is_symlink() and (not folder.exists() or folder.is_dir()),
            "invalid batch folder")
    dest = folder / (slot["name"] + ".png")
    require(not dest.is_symlink() and not dest.exists(), f"refusing to replace {dest}")
    return dest


def save_new(target, raw):
    # Install fully written files with a hard link, which fails if the name exists.
    target.parent.mkdir(exist_ok=True, mode=0o700)
    require(not target.parent.is_symlink(), "unsafe batch folder")
    with tempfile.NamedTemporaryFile(dir=target.parent) as tmp:
        tmp.write(raw)
        tmp.flush()
        target.hardlink_to(tmp.name)


def decode(raw):
    from PIL import Image
    try:
        source = Image.open(BytesIO(raw), formats=["PNG"])
    except Image.DecompressionBombError as exc:
        raise ValueError("oversized PNG") from exc
    with source as image:
        require(image.width * image.height <= MAX_PIXELS and not image.is_animated,
                "expected a single PNG up to 24 megapixels")
        image.verify()
    with Image.open(BytesIO(raw), formats=["PNG"]) as image:
        return image.convert("RGBA")


def generate(adapter, slot):
    # A local executable chosen by the operator, never supplied by the brief.
    with tempfile.TemporaryFile() as output:
        result = subprocess.run([str(adapter)], input=json.dumps(slot).encode(),
                                stdout=output, stderr=subprocess.DEVNULL, timeout=300)
        require(result.returncode == 0, "adapter failed")
        output.seek(0)
        raw = output.read(MAX_FILE + 1)
    require(0 < len(raw) <= MAX_FILE, "invalid adapter output size")
    return raw


def run(args):
    slots = requests(args.brief)
    if args.slot is not None:
        slots = [s for s in slots if s["name"] == args.slot]
        require(slots, "unknown slot")
    if args.command == "plan":
        for slot in slots:
            print(json.dumps(slot))
        return
    from PIL import Image, ImageOps
    archive, output = directory(args.archive), directory(args.output)
    require(not archive.is_relative_to(output) and not output.is_relative_to(archive),
            "archive and output must be separate trees")
    if args.command == "generate":
        require(args.allow_spend and args.adapter.is_absolute() and args.adapter.is_file()
                and not args.adapter.is_symlink(), "supply an approved absolute adapter path")
    if args.command == "import":
        inbox = directory(args.inbox)
    jobs = []
    for slot in slots:
        dest = destination(output, slot)
        if args.command == "export":
            source = archive / slot["batch"] / dest.name
            require(not source.parent.is_symlink(), "unsafe archive path")
        else:
            source = destination(archive, slot)
        jobs.append((slot, source, dest))
    for slot, source, dest in jobs:
        if args.command == "generate":
            raw = generate(args.adapter, slot)
        else:
            raw = read_bytes(source if args.command == "export" else inbox / dest.name, MAX_FILE)
        original = decode(raw)
        if args.command != "export":
            save_new(source, raw)
        size = slot["width"], slot["height"]
        fitted = ImageOps.fit(ImageOps.exif_transpose(original), size, Image.Resampling.LANCZOS)
        # Rebuild from pixels to drop source metadata from the public copy.
        buf = BytesIO()
        Image.frombytes("RGBA", size, fitted.tobytes()).save(buf, "PNG", optimize=True)
        save_new(dest, buf.getvalue())
        print(json.dumps(dict(file=dest.name, width=size[0], height=size[1],
                              original_sha256=sha256(raw).hexdigest(),
                              export_sha256=sha256(buf.getvalue()).hexdigest())), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "import", "generate", "export"):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("brief", type=Path)
        sub.add_argument("--slot")
        if name != "plan":
            sub.add_argument("--archive", type=Path, required=True)
            sub.add_argument("--output", type=Path, required=True)
        if name == "import":
            sub.add_argument("--inbox", type=Path, required=True)
        if name == "generate":
            sub.add_argument("--adapter", type=Path, required=True)
            sub.add_argument("--allow-spend", action="store_true", required=True)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, ImportError, SyntaxError, subprocess.TimeoutExpired) as err:
        parser.exit(1, f"handoff: {err}\n")


if __name__ == "__main__":
    main()
