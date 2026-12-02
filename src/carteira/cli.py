"""Command line interface (argparse)."""

from __future__ import annotations

import argparse
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import collectors, db, importer, messages


def _pct(part: int, total: int) -> Decimal:
    if total == 0:
        return Decimal("0.00")
    return (Decimal(part) * 100 / Decimal(total)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _table(headers: list[str], rows: list[list[str]], indent: str = "  ") -> list[str]:
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]

    def fmt(cells: list[str]) -> str:
        return indent + "  ".join(c.ljust(w) for c, w in zip(cells, widths)).rstrip()

    return [fmt(headers)] + [fmt(r) for r in rows]


def cmd_import(args: argparse.Namespace, conn) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(messages.ERR_PREFIX.format(message=messages.IMPORT_FILE_NOT_FOUND.format(path=path)))
        return 1
    try:
        result = importer.import_csv(conn, path)
    except importer.RowError as exc:
        print(messages.ERR_PREFIX.format(message=exc))
        return 1
    print(messages.IMPORT_DONE.format(count=result.imported, path=path))
    if result.errors:
        print(messages.IMPORT_ERRORS_HEADER.format(count=len(result.errors)))
        for line, message in result.errors:
            print(messages.IMPORT_ERROR_LINE.format(line=line, message=message))
        return 1
    return 0


def cmd_show(args: argparse.Namespace, conn) -> int:
    positions = db.latest_positions(conn)
    if not positions:
        print(messages.SHOW_EMPTY)
        return 0
    targets = db.get_targets(conn)
    values = [db.position_value_cents(p) for p in positions]
    total = sum(values)

    print(messages.SHOW_TITLE)
    for asset_class in db.ASSET_CLASSES:
        items = [(p, v) for p, v in zip(positions, values) if p["asset_class"] == asset_class]
        class_total = sum(v for _, v in items)
        target = targets.get(asset_class)
        print()
        print(messages.SHOW_CLASS_LINE.format(
            label=messages.CLASS_LABELS[asset_class],
            value=messages.format_brl(class_total),
            current=messages.format_decimal(_pct(class_total, total)),
            target=messages.SHOW_TARGET_NOT_SET if target is None
            else messages.format_decimal(Decimal(target) / 100),
        ))
        if not items:
            print(messages.SHOW_NO_POSITIONS)
        elif asset_class == "fixed_income":
            print("\n".join(_table(
                [messages.HDR_NAME, messages.HDR_ISSUER, messages.HDR_RATE,
                 messages.HDR_MATURITY, messages.HDR_INVESTED],
                [[p["name"], p["issuer"],
                  f"{messages.format_decimal(p['rate'])}% {p['index_type']}",
                  p["maturity_date"], messages.format_brl(v)] for p, v in items])))
        else:
            print("\n".join(_table(
                [messages.HDR_TICKER, messages.HDR_NAME, messages.HDR_QUANTITY,
                 messages.HDR_AVG_PRICE, messages.HDR_VALUE],
                [[p["ticker"], p["name"], messages.format_quantity(p["quantity"]),
                  messages.format_brl(p["avg_price"]), messages.format_brl(v)]
                 for p, v in items])))

    print()
    print(messages.SHOW_TOTAL.format(total=messages.format_brl(total)))
    target_sum = sum(targets.values())
    if target_sum != 10000:
        print(messages.SHOW_TARGETS_SUM_WARNING.format(
            total=messages.format_decimal(Decimal(target_sum) / 100)))
    return 0


def cmd_set_target(args: argparse.Namespace, conn) -> int:
    asset_class = args.asset_class.lower()
    if asset_class not in db.ASSET_CLASSES:
        print(messages.ERR_PREFIX.format(message=messages.ERR_UNKNOWN_CLASS_CLI.format(
            value=args.asset_class, allowed=", ".join(db.ASSET_CLASSES))))
        return 1
    try:
        pct = db.parse_pct(args.pct)
        db.set_target(conn, asset_class, pct)
    except db.TargetError as exc:
        print(messages.ERR_PREFIX.format(message=exc))
        return 1
    print(messages.TARGET_SET.format(
        label=messages.CLASS_LABELS[asset_class],
        pct=messages.format_decimal(Decimal(pct) / 100)))
    return 0


def cmd_update(args: argparse.Namespace, conn) -> int:
    print(messages.UPDATE_TITLE)
    failures = 0
    for result in collectors.run(conn, only=args.only):
        label = messages.UPDATE_LABELS[result.name]
        if result.failures:
            print(messages.UPDATE_FAIL_LINE.format(label=label, added=result.added))
            for detail in result.failures:
                print(messages.UPDATE_FAIL_DETAIL.format(detail=detail))
        else:
            print(messages.UPDATE_OK_LINE.format(label=label, added=result.added))
        failures += len(result.failures)
    print(messages.UPDATE_SUMMARY_FAIL.format(count=failures) if failures
          else messages.UPDATE_SUMMARY_OK)
    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    allowed = ", ".join(db.ASSET_CLASSES)
    parser = argparse.ArgumentParser(prog="carteira", description=messages.CLI_DESCRIPTION)
    parser.add_argument("--db", help=messages.CLI_HELP_DB)
    sub = parser.add_subparsers(dest="command", required=True)

    p_import = sub.add_parser("import", help=messages.CLI_HELP_IMPORT)
    p_import.add_argument("file", help=messages.CLI_HELP_IMPORT_FILE)
    p_import.set_defaults(func=cmd_import)

    p_show = sub.add_parser("show", help=messages.CLI_HELP_SHOW)
    p_show.set_defaults(func=cmd_show)

    p_update = sub.add_parser("update", help=messages.CLI_HELP_UPDATE)
    p_update.add_argument("--only", choices=list(collectors.COLLECTORS),
                          help=messages.CLI_HELP_ONLY.format(allowed="|".join(collectors.COLLECTORS)))
    p_update.set_defaults(func=cmd_update)

    p_target = sub.add_parser("set-target", help=messages.CLI_HELP_SET_TARGET)
    p_target.add_argument("asset_class", help=messages.CLI_HELP_CLASS.format(allowed=allowed))
    p_target.add_argument("pct", help=messages.CLI_HELP_PCT)
    p_target.set_defaults(func=cmd_set_target)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    conn = db.connect(args.db or db.get_db_path())
    try:
        return args.func(args, conn)
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
