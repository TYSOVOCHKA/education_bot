from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from tgbot.config import load_config
from tgbot.db.engine import create_engine, create_session_factory
from tgbot.services.importer import import_directory, import_file

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "questions"


async def run(paths: list[Path]) -> int:
    config = load_config()
    engine = create_engine(config.db)
    session_factory = create_session_factory(engine)
    failed = 0
    async with session_factory() as session:
        if paths:
            for path in paths:
                result = await import_file(session, path)
                print(
                    f"{path.name}: создано {result.created}, обновлено {result.updated}, "
                    f"ошибок {len(result.errors)}"
                )
                for error in result.errors:
                    print(f"  ! {error}")
                failed += len(result.errors)
        else:
            result = await import_directory(session, DATA_DIR)
            print(
                f"Каталог {DATA_DIR.name}: создано {result.created}, "
                f"обновлено {result.updated}, ошибок {len(result.errors)}"
            )
            for error in result.errors:
                print(f"  ! {error}")
            failed = len(result.errors)
    await engine.dispose()
    return 1 if failed else 0


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    paths = [Path(arg) for arg in sys.argv[1:]]
    raise SystemExit(asyncio.run(run(paths)))


if __name__ == "__main__":
    main()
