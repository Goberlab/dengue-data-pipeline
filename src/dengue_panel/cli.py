"""A JSON object per verified build. Diagnostics go only to stderr."""

import argparse
import json
import sys

from .client import follow, sync
from .manifest import FeedError, NotReady


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="dengue", description="Verified Peru dengue panel releases"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    pull = commands.add_parser("sync", help="Verify the current build and cache changed files")
    pull.add_argument("--feed", help="Local directory or github://Goberlab/dengue-panel (default)")
    pull.add_argument("--cache", help="Private local consumer cache (DENGUE_CACHE)")
    pull.add_argument("--pin", help="An exact release SHA-256 instead of the current release")
    pull.add_argument("--offline", action="store_true", help="Use only verified cached files")
    pull.add_argument(
        "--replay-mode",
        choices=["strict_as_of", "closed_retrospective"],
        default="strict_as_of",
        help="Opt in to a specific training replay mode",
    )
    pull.add_argument(
        "--require", choices=["training", "forecast"], help="Fail if the requested job is not ready"
    )
    pull.add_argument("--watch", action="store_true", help="Follow the feed in the foreground")
    pull.add_argument("--after", help="With --watch, resume after the last processed pin")
    pull.add_argument(
        "--interval", type=float, default=30, help="Seconds between checks (default 30)"
    )
    push = commands.add_parser("publish", help="Validate and publish a staged local release")
    push.add_argument(
        "staging", help="Directory containing release.json and prepared Parquet files"
    )
    push.add_argument("--feed", help="Local release directory (DENGUE_FEED)")
    args = parser.parse_args(argv)
    if args.command == "sync" and args.replay_mode != "strict_as_of" and args.require != "training":
        parser.error("--replay-mode closed_retrospective requires --require training")

    try:
        if args.command == "publish":
            from .publisher import publish

            build = publish(args.staging, feed=args.feed)
        elif args.watch:
            if args.pin or args.offline or args.require:
                parser.error(
                    "--watch emits every verified release. Use --after and inspect ready_for."
                )
            for build in follow(
                args.feed, cache=args.cache, after=args.after, interval=args.interval
            ):
                print(json.dumps(build.receipt()), flush=True)
            return 0
        else:
            if args.after is not None:
                parser.error("--after requires --watch")
            build = sync(
                args.feed,
                cache=args.cache,
                pin=args.pin,
                offline=args.offline,
                require=args.require,
                replay_mode=args.replay_mode,
            )
        print(json.dumps(build.receipt()), flush=True)
        return 0
    except (FeedError, OSError) as exc:
        held = isinstance(exc, NotReady)
        print(
            json.dumps({"status": "not_ready" if held else "error", "reason": str(exc)}),
            file=sys.stderr,
        )
        return 3 if held else 1
    except KeyboardInterrupt:
        return 130
