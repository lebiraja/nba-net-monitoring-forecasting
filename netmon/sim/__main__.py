"""CLI entrypoint for ``python -m netmon.sim``."""

from __future__ import annotations

import argparse
import os
import signal
import threading

from netmon.sim.generate import generate, write
from netmon.sim.replay import run_replay


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m netmon.sim")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Generate a deterministic synthetic dataset")
    gen.add_argument("--scenario", required=True, choices=("demo", "eval"))
    gen.add_argument("--seed", required=True, type=int)
    gen.add_argument("--out", required=True)
    gen.add_argument("--noise-scale", type=float, default=1.0)

    rep = sub.add_parser("replay", help="Replay a synthetic dataset into TimescaleDB")
    rep.add_argument("--scenario", required=True, choices=("demo", "eval"))
    rep.add_argument("--seed", required=True, type=int)
    rep.add_argument(
        "--speed",
        type=float,
        default=float(os.environ.get("REPLAY_SPEED", "600")),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "generate":
        ds = generate(scenario=args.scenario, seed=args.seed, noise_scale=args.noise_scale)
        write(ds, args.out)
        return 0

    stop_event = threading.Event()

    def _handle_signal(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)
    try:
        run_replay(
            scenario=args.scenario,
            seed=args.seed,
            speed=args.speed,
            stop_event=stop_event,
        )
    except KeyboardInterrupt:
        stop_event.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
