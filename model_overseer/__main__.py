import argparse
import json
import os
from pathlib import Path
import shutil
import sys

from . import Anthropic, OpenAI, ProviderError, ReviewError, supervise
from .core import validate_files
from .demo import _GOAL, DemoBuilder, DemoSupervisor


def export_project(files, folder):
    validate_files(files)
    folder.mkdir(exist_ok=False)
    try:
        for path, content in files.items():
            dest = folder.joinpath(*path.split("/"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("x", encoding="utf-8", newline="") as fp:
                fp.write(content)
    except (OSError, UnicodeError):
        shutil.rmtree(folder)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review model-generated project files in stages.")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--goal", help="Short non-sensitive description of the project")
    inputs.add_argument("--goal-file", type=Path, help="UTF-8 text file containing the goal")
    inputs.add_argument("--demo", action="store_true", help="Run a built-in example without API keys or network")
    parser.add_argument("--openai-model", default=os.environ.get("OPENAI_MODEL"))
    parser.add_argument("--claude-model", default=os.environ.get("ANTHROPIC_MODEL"))
    parser.add_argument("--builder", choices=("openai", "claude"), default="openai")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True, help="Path to a new directory")
    args = parser.parse_args(argv)
    if args.out.exists() or args.out.is_symlink() or not args.out.parent.is_dir():
        parser.error("--out must be a new directory under an existing parent")
    if args.demo:
        if args.builder != "openai":
            parser.error("--builder is for API runs; the demo uses fixtures")
        goal, builder, supervisor = _GOAL, DemoBuilder(), DemoSupervisor()
    else:
        if not args.openai_model or not args.claude_model:
            parser.error("Choose available model IDs using flags or OPENAI_MODEL and ANTHROPIC_MODEL")
        if not os.environ.get("OPENAI_API_KEY") or not os.environ.get("ANTHROPIC_API_KEY"):
            parser.error("Set OPENAI_API_KEY and ANTHROPIC_API_KEY in your environment")
        goal = args.goal
        if args.goal_file is not None:
            try:
                if not args.goal_file.is_file():
                    parser.error("--goal-file must be a regular UTF-8 text file")
                with args.goal_file.open(encoding="utf-8-sig") as fp:
                    goal = fp.read(8_001)
            except (OSError, UnicodeError):
                parser.error("Could not read --goal-file as UTF-8")
        models = {
            "openai": OpenAI(args.openai_model, os.environ["OPENAI_API_KEY"]),
            "claude": Anthropic(args.claude_model, os.environ["ANTHROPIC_API_KEY"]),
        }
        reviewer = "claude" if args.builder == "openai" else "openai"
        builder, supervisor = models[args.builder], models[reviewer]
    try:
        result = supervise(
            goal, builder, supervisor, max_attempts=args.attempts,
            on_event=lambda event: print(json.dumps(event), file=sys.stderr, flush=True),
        )
        export_project(result.files, args.out)
    except (OSError, ProviderError, ReviewError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"out": str(args.out), "calls": result.calls, "demo": args.demo,
                      "milestones": list(result.plan), "files": sorted(result.files),
                      "dependency_suggestions": result.dependencies}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
