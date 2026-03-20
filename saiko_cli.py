from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys


MAIN_PY_TEMPLATE = '''from saiko_widget import SaikoWidget
from saiko_layout_widgets import Column


class Text(SaikoWidget):
    def __init__(self, value: str) -> None:
        super().__init__()
        self.value = value

    def render(self) -> dict[str, str]:
        return {"type": "Text", "value": self.value}


def create_app() -> Column:
    return Column(children=[Text("Hello World from SAIKO")])


if __name__ == "__main__":
    app = create_app()
    print(app.render())
'''


def create_project(project_name: str, base_dir: Path | None = None) -> Path:
    root = (base_dir or Path.cwd()) / project_name

    if root.exists():
        raise FileExistsError(f"Project already exists: {root}")

    (root / "android").mkdir(parents=True, exist_ok=False)
    (root / "ios").mkdir(parents=True, exist_ok=False)
    (root / "main.py").write_text(MAIN_PY_TEMPLATE, encoding="utf-8")

    return root


def _run_step(command: list[str], *, cwd: Path, description: str) -> None:
    print(f"[saiko-cli] {description}")
    try:
        subprocess.run(command, cwd=str(cwd), check=True)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Required command was not found: {command[0]}") from exc
    except subprocess.CalledProcessError as exc:
        joined = " ".join(command)
        raise RuntimeError(f"Command failed ({exc.returncode}): {joined}") from exc


def run_android(project_dir: Path, package_name: str, launch_activity: str) -> None:
    main_py = project_dir / "main.py"
    android_dir = project_dir / "android"

    if not main_py.exists():
        raise RuntimeError(f"Could not find Python entry file: {main_py}")

    if not android_dir.exists():
        raise RuntimeError(f"Could not find Android directory: {android_dir}")

    # Step 1: Compile Python source to bytecode.
    _run_step(
        [sys.executable, "-m", "py_compile", str(main_py)],
        cwd=project_dir,
        description="Compiling Python application",
    )

    # Step 2: Mock Android Gradle packaging build.
    _run_step(
        [
            sys.executable,
            "-c",
            (
                "from pathlib import Path; "
                "apk = Path('android/app/build/outputs/apk/debug/app-debug.apk'); "
                "apk.parent.mkdir(parents=True, exist_ok=True); "
                "apk.write_bytes(b'MOCK_APK_FROM_SAIKO'); "
                "print(f'Mock Gradle build complete: {apk}')"
            ),
        ],
        cwd=project_dir,
        description="Packaging app with mock Android Gradle build",
    )

    apk_path = project_dir / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"

    # Step 3: Install and launch via ADB on a connected emulator/device.
    _run_step(["adb", "wait-for-device"], cwd=project_dir, description="Waiting for connected emulator/device")
    _run_step(["adb", "install", "-r", str(apk_path)], cwd=project_dir, description="Installing APK via ADB")
    _run_step(
        ["adb", "shell", "am", "start", "-n", f"{package_name}/{launch_activity}"],
        cwd=project_dir,
        description="Launching Android app via ADB",
    )

    print("[saiko-cli] Android run flow completed successfully")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="saiko-cli", description="SAIKO command-line interface")
    subparsers = parser.add_subparsers(dest="command")

    create_parser = subparsers.add_parser("create", help="Create a new SAIKO project")
    create_parser.add_argument("project_name", help="Name of the project folder to create")

    run_parser = subparsers.add_parser("run", help="Run a SAIKO project target")
    run_subparsers = run_parser.add_subparsers(dest="run_target")

    run_android_parser = run_subparsers.add_parser("android", help="Build and run on Android emulator/device")
    run_android_parser.add_argument(
        "--project-dir",
        default=".",
        help="Path to the SAIKO project root (default: current directory)",
    )
    run_android_parser.add_argument(
        "--package-name",
        default="com.saiko.app",
        help="Android package name used to launch the app",
    )
    run_android_parser.add_argument(
        "--activity",
        default=".MainActivity",
        help="Android launch activity",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "create":
        try:
            project_root = create_project(args.project_name)
        except FileExistsError as exc:
            print(str(exc), file=sys.stderr)
            return 1

        print(f"Created SAIKO project at: {project_root}")
        print("Generated:")
        print(f"- {project_root / 'main.py'}")
        print(f"- {project_root / 'android'}")
        print(f"- {project_root / 'ios'}")
        return 0

    if args.command == "run" and args.run_target == "android":
        try:
            run_android(
                project_dir=Path(args.project_dir).resolve(),
                package_name=args.package_name,
                launch_activity=args.activity,
            )
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
