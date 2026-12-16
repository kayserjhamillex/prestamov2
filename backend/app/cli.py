"""Comandos de mantenimiento: `python -m app.cli init` (valores por defecto) | `seed` (datos demo)."""

import sys

from app.core.config import settings
from app.core.database import SessionLocal
from app.services.defaults import ensure_defaults


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "init"
    with SessionLocal() as db:
        if cmd == "init":
            ensure_defaults(db)
            print("Configuración inicial verificada.")
            if settings.SEED_DEMO_ON_START:
                from app.seed import run_seed

                run_seed(db, on_start=True)
        elif cmd == "seed":
            from app.seed import run_seed

            ensure_defaults(db)
            run_seed(db)
        else:
            print(f"Comando desconocido: {cmd}")
            sys.exit(1)


if __name__ == "__main__":
    main()
