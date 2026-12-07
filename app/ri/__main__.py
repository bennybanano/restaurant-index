"""CLI:  python -m ri <command> [city]

  serve                      run the web app (also runs the scheduler)
  collect <city> [sources] [--force] [--budget google=1.5,tripadvisor=0.5]
                             collect now (sources: google,tripadvisor,wolt,foodora,osm)
  rebuild <city>             re-match and re-score from stored snapshots
  seed-export <city>         write latest snapshots to data/seed/<city>
  report <city>              print platform statistics and top lists
  static-export <dir>        write a server-less copy of the site with all city bundles
"""
from __future__ import annotations

import sys


def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "serve":
        from .web import serve
        serve()
    elif cmd == "collect":
        from .pipeline import collect
        pos = [a for i, a in enumerate(rest) if not a.startswith("--") and (i == 0 or rest[i - 1] != "--budget")]
        srcs = pos[1].split(",") if len(pos) > 1 else ["wolt", "foodora", "osm", "google", "tripadvisor"]
        budgets = {}
        if "--budget" in rest:
            for kv in rest[rest.index("--budget") + 1].split(","):
                k, v = kv.split("=")
                budgets[k] = float(v)
        collect(pos[0], srcs, force="--force" in rest, budgets=budgets)
    elif cmd == "rebuild":
        from .pipeline import rebuild
        rebuild(rest[0])
    elif cmd == "seed-export":
        from .pipeline import export_seed
        export_seed(rest[0])
    elif cmd == "static-export":
        from .export import export_static
        export_static(rest[0])
    elif cmd == "report":
        from .report import report
        report(rest[0])
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
