"""Run with: python -m bellproof (opens the app) or python -m bellproof <command>"""

import argparse
import sys
from pathlib import Path

from . import backends, claims, exam, launch, marking
from .checker import Checker
from .evidence import RepoIndex, fetch_repo

CONFIRMED_FILE = Path("data") / "confirmed.txt"  # your private list, never uploaded


def folders_for(repos, update=False):
    found = {}
    for repo in dict.fromkeys(repos):
        print(f"Getting {repo} ...", file=sys.stderr)
        found[repo] = fetch_repo(repo, update=update)
    return found


def make_cached(args):
    return backends.Cached(backends.make_backend(args.backend, args.model), batch=args.batch)


def confirmed_lines():
    if not CONFIRMED_FILE.exists():
        return []
    return [l for l in CONFIRMED_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]


def cmd_check(args):
    folders = folders_for(args.repo, args.update)
    backend = make_cached(args)
    checker = Checker(RepoIndex.from_folders(folders), backend, args.repo, confirmed_lines())
    for claim in claims.split(args.text, backend):
        result = checker.check(claim)
        print(f"\n[{result.verdict.replace('_', ' ').upper()}] {claim}")
        print(f"    why: {result.reason}")
        if result.quote:
            print(f"    proof: {result.ref} ({result.strength}): {result.quote.strip()[:150]}")
        if result.softer:
            print(f"    softer wording (check it again before using): {result.softer}")


def cmd_mark(args):
    every = exam.load_claims()
    marking.mark(every, folders_for(c["repo"] for c in every), exam.EXAM_DIR / "answers.jsonl")


def cmd_mark_posts(args):
    marking.mark_posts(exam.read_jsonl(exam.EXAM_DIR / "posts.jsonl"), exam.EXAM_DIR / "splits.jsonl")


def chosen(args):
    every = exam.load_claims()
    return every if args.half == "all" else [c for c in every if c["half"] == args.half]


def cmd_run(args):
    some = chosen(args)
    backend = make_cached(args)
    out = exam.run_path(backend)
    exam.run_exam(some, backend, folders_for(c["repo"] for c in some), out)
    print(f"Done. Saved in {out}. See the score with: python -m bellproof score --backend {args.backend}")


def cmd_score(args):
    some = [c for c in exam.load_claims() if c["half"] == args.half]
    backend = backends.make_backend(args.backend, args.model)
    answers = exam.load_latest(exam.EXAM_DIR / "answers.jsonl", some, "claim")
    run = exam.load_latest(exam.run_path(backend), some, "claim")
    result = exam.score(some, answers, run)
    if args.half == "locked" and result["compared"]:
        # Every look is written down: a half you keep peeking at is not locked.
        exam.add_line(exam.EXAM_DIR / "locked_log.jsonl",
                      {"at": exam.now(), "backend": backend.name, "model": backend.model})
    print(exam.report(result, args.half, f"{backend.name} {backend.model}"))

    gold = exam.load_latest(exam.EXAM_DIR / "splits.jsonl",
                            exam.read_jsonl(exam.EXAM_DIR / "posts.jsonl"), "text")
    if args.splitting and gold:
        posts = exam.read_jsonl(exam.EXAM_DIR / "posts.jsonl")
        found, wanted, made = exam.score_splitting(posts, gold, make_cached(args))
        print("\nSplitting posts into claims:")
        print(exam.rate_line("  your claims that were found (recall)", found, wanted))
        print(exam.rate_line("  claims made that match yours (precision)", found, made))
        print(f"  missed claims: {wanted - found}")


def parser():
    top = argparse.ArgumentParser(prog="bellproof", description="Check claims against public code.")
    commands = top.add_subparsers(dest="command")
    top.set_defaults(handler=launch.start, no_browser=False)

    def add(name, handler, help_text, ai=False):
        sub = commands.add_parser(name, help=help_text)
        sub.set_defaults(handler=handler)
        if ai:
            sub.add_argument("--backend", choices=["claude", "ollama"], default="claude")
            sub.add_argument("--model", help="default: haiku for claude, qwen3:4b for ollama")
            sub.add_argument("--batch", type=int, help="stop after this many new AI calls")
        return sub

    sub = add("open", launch.start, "open the app in your browser (same as no command)")
    sub.add_argument("--no-browser", action="store_true", help="only print the start link")
    sub = add("check", cmd_check, "check a piece of text", ai=True)
    sub.add_argument("text")
    sub.add_argument("--repo", action="append", required=True, help="owner/name, can repeat")
    sub.add_argument("--update", action="store_true", help="pull the newest version first")
    add("mark", cmd_mark, "give the right answers for the exam")
    add("mark-posts", cmd_mark_posts, "list the claims in a few posts (tests splitting)")
    sub = add("run", cmd_run, "let the checker take the exam", ai=True)
    sub.add_argument("--half", choices=["practice", "locked", "all"], default="practice")
    sub = add("score", cmd_score, "compare the checker with your answers", ai=True)
    sub.add_argument("--half", choices=exam.HALVES, default="practice")
    sub.add_argument("--splitting", action="store_true", help="also score claim splitting (uses the AI)")
    return top


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # old Windows consoles cannot print everything
    args = parser().parse_args(argv)
    try:
        args.handler(args)
    except backends.Pause as pause:
        print(f"\nPaused: {pause}\nEverything so far is saved. Run the same command again to continue.")
        return 2
    except (backends.BackendError, RuntimeError, ValueError) as error:
        print(f"\nError: {error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Your work is saved.")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
