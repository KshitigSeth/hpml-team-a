#!/usr/bin/env python3
"""Install the custom observation widget into a clean isolated data directory."""

import argparse
from pathlib import Path
import shutil


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "engine", type=Path, help="Extracted Recoil 2026.07.04 directory"
    )
    parser.add_argument("data", type=Path, help="Isolated engine write directory")
    parser.add_argument("--max-frame", type=int, default=1800)
    parser.add_argument("--max-events", type=int, default=2000)
    parser.add_argument("--speed", type=int, default=1)
    parser.add_argument("--full-match", action="store_true")
    parser.add_argument("--auto-quit", action="store_true")
    parser.add_argument('--start-frame', type=int, default=0)
    parser.add_argument('--capture-format', choices=('legacy', 'compact', 'control', 'native', 'native-field'), default='legacy')
    parser.add_argument('--flush-frames', type=int)
    parser.add_argument('--profile', action='store_true')
    parser.add_argument('--gc-step-kib', type=int)
    args = parser.parse_args()
    if args.max_frame < 0 or args.max_events < 0 or args.speed < 1:
        parser.error("frame/event limits must be nonnegative and speed positive")
    if not 0 <= args.start_frame <= args.max_frame or (args.full_match and args.start_frame):
        parser.error('A section must have 0 <= start <= end; full matches must start at frame zero')
    flush_frames = args.flush_frames if args.flush_frames is not None else (1 if args.capture_format == 'legacy' else 300)
    if flush_frames < 1:
        parser.error('flush-frames must be positive')
    gc_step = args.gc_step_kib if args.gc_step_kib is not None else (0 if args.capture_format in ('legacy', 'control') else 1024)
    if gc_step < 0:
        parser.error('gc-step-kib must be nonnegative')
    engine, data = args.engine.resolve(), args.data.resolve()
    if not (engine / "spring-headless").is_file():
        parser.error(f"spring-headless not found in {engine}")
    config = data / "LuaUI/Config/BYAR.lua"
    if config.exists():
        parser.error(f"Existing configuration would be overwritten: {config}")
    if (data / "springsettings.cfg").exists():
        parser.error(f"Existing settings would be overwritten: {data / 'springsettings.cfg'}")
    for name in ("base", "fonts"):
        if not (engine / name).is_dir():
            parser.error(f"Engine directory is missing {name}")
    for name in ("maps", "demos", "LuaUI/Widgets", "LuaUI/Config"):
        (data / name).mkdir(parents=True, exist_ok=True)
    for name in ("base", "fonts"):
        target = data / name
        if not target.exists() and not target.is_symlink():
            target.symlink_to(engine / name, target_is_directory=True)
    source = Path(__file__).resolve().parents[1] / "lua"
    shutil.copy2(source / "bar_proof_common.lua", data)
    shutil.copy2(source / 'bar_capture_compact.lua', data)
    shutil.copy2(source / 'bar_capture_native.lua', data)
    shutil.copy2(source / "bar_state_command_proof_widget.lua", data / "LuaUI/Widgets")
    settings = data / "springsettings.cfg"
    if settings.exists():
        parser.error(f"Existing settings would be overwritten: {settings}")
    settings.write_text(
        f"BarProofMaxFrame = {args.max_frame}\n"
        f"BarProofStartFrame = {args.start_frame}\n"
        f"BarProofCaptureFormat = {('legacy','compact','control','native','native-field').index(args.capture_format)}\n"
        f"BarProofFlushFrames = {flush_frames}\n"
        f"BarProofProfile = {int(args.profile)}\n"
        f"BarProofGCStepKB = {gc_step}\n"
        f"BarProofMaxEvents = {args.max_events}\n"
        f"BarProofPlaybackSpeed = {args.speed}\n"
        f"BarProofFullMatch = {int(args.full_match)}\n"
        f"BarProofAutoQuit = {int(args.auto_quit)}\n"
        "HangTimeout = 120\n", encoding="utf-8"
    )
    config.write_text(
        "return {allowUserWidgets=true, "
        "order={['BAR State Command Proof Widget']=1}, data={}}\n",
        encoding="utf-8",
    )
    print(f"Installed observation widget in {data}")


if __name__ == "__main__":
    main()
