#!/usr/bin/env python3
import sys

if not sys.flags.isolated or not sys.flags.no_site:
    raise SystemExit(
        "Invoke this launcher as `python -I -S tools/workshop_puppets.py ...`."
    )

import importlib.util
import tempfile
from pathlib import Path


class SourceLoader:
    def __init__(self, source: Path) -> None:
        self.source = source

    def create_module(self, _spec):
        return None

    def exec_module(self, module) -> None:
        module.__file__ = str(self.source)
        source = self.source.read_bytes()
        code = compile(source, str(self.source), "exec", dont_inherit=True)
        exec(code, module.__dict__)


class SourceOnlyFinder:
    def __init__(self, package_root: Path) -> None:
        self.package_root = package_root

    def find_spec(self, fullname, _path=None, _target=None):
        prefix = "workshop_puppets"
        if fullname != prefix and not fullname.startswith(f"{prefix}."):
            return None
        relative = fullname.split(".")[1:]
        base = self.package_root.joinpath(*relative)
        if len(relative) > 1 or (relative and (base / "__init__.py").is_file()):
            raise ModuleNotFoundError(
                f"Refusing to load an unbound subpackage for {fullname!r}."
            )
        source = (
            self.package_root / "__init__.py" if not relative else base / "__init__.py"
        )
        is_package = source.is_file()
        if not is_package:
            source = base.with_suffix(".py")
        if not source.is_file():
            raise ModuleNotFoundError(
                f"Refusing to load a non-source module for {fullname!r}."
            )
        return importlib.util.spec_from_loader(
            fullname,
            SourceLoader(source),
            is_package=is_package,
            origin=str(source),
        )


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    package_root = root / "src" / "workshop_puppets"
    with tempfile.TemporaryDirectory(prefix="workshop-puppets-pycache-") as cache:
        sys.pycache_prefix = cache
        sys.dont_write_bytecode = True
        sys.meta_path.insert(0, SourceOnlyFinder(package_root))
        from workshop_puppets.cli import main as cli_main

        return cli_main()


if __name__ == "__main__":
    raise SystemExit(main())
