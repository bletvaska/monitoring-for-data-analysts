"""Command line tool for switching faults and speed while the generator runs.

    python -m sensor_generator.cli status
    python -m sensor_generator.cli on battery --sensors 7 12
    python -m sensor_generator.cli on partial --fraction 0.5
    python -m sensor_generator.cli on duplicate_batch --count 2
    python -m sensor_generator.cli on schema_change --rename temperature=temp
    python -m sensor_generator.cli off battery
    python -m sensor_generator.cli off all
    python -m sensor_generator.cli speed 48
"""
from __future__ import annotations

import argparse
import copy

import pandas as pd

from .config import TIME_FORMAT, Settings
from .faults import DEFAULT_PARAMS, FAULTS, load_control, save_control
from .storage import create_storage

ALL = "all"


def parse_rename(pairs: list[str]) -> dict[str, str]:
    rename = {}
    for pair in pairs:
        old, sep, new = pair.partition("=")
        if not sep or not old or not new:
            raise argparse.ArgumentTypeError(f"Expected OLD=NEW, got '{pair}'")
        rename[old] = new
    return rename


def fault_params(args: argparse.Namespace) -> dict:
    params = copy.deepcopy(DEFAULT_PARAMS[args.fault])
    if args.sensors:
        params["sensors"] = args.sensors
    if args.fraction is not None:
        params["fraction"] = args.fraction
    if args.count is not None:
        params["count"] = args.count
    if args.rename:
        params["rename"] = parse_rename(args.rename)
    return params


def print_status(control: dict) -> None:
    print(f"speed: {control.get('speed') or 'default (SPEED env)'}")
    for name, description in FAULTS.items():
        fault = control["faults"].get(name, {})
        state = "ON " if fault.get("enabled") else "off"
        details = {k: v for k, v in fault.items() if k != "enabled"} if fault.get("enabled") else ""
        print(f"  [{state}] {name:<16} {description} {details}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="faults", description="Switch generator faults and speed.")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("status", help="show speed and faults")

    on = commands.add_parser("on", help="switch a fault on")
    on.add_argument("fault", choices=FAULTS)
    on.add_argument("--sensors", type=int, nargs="+", help="sensor ids (dead_sensor, battery)")
    on.add_argument("--fraction", type=float, help="share of rows kept (partial)")
    on.add_argument("--count", type=int, help="how many batches to duplicate (duplicate_batch)")
    on.add_argument("--rename", nargs="+", metavar="OLD=NEW", help="column renames (schema_change)")

    off = commands.add_parser("off", help="switch a fault off")
    off.add_argument("fault", choices=[*FAULTS, ALL])

    speed = commands.add_parser("speed", help="change replay speed (24 = 1 hour is 1 day)")
    speed.add_argument("value", type=float)

    args = parser.parse_args(argv)
    storage = create_storage(Settings.from_env())
    control = load_control(storage)

    if args.command == "on":
        control["faults"][args.fault] = {
            "enabled": True,
            "since": pd.Timestamp.now(tz="UTC").strftime(TIME_FORMAT),
            **fault_params(args),
        }
    elif args.command == "off":
        names = list(FAULTS) if args.fault == ALL else [args.fault]
        for name in names:
            if name in control["faults"]:
                control["faults"][name]["enabled"] = False
    elif args.command == "speed":
        if args.value <= 0:
            parser.error("speed must be positive")
        control["speed"] = args.value

    if args.command != "status":
        save_control(storage, control)
    print_status(control)


if __name__ == "__main__":
    main()
