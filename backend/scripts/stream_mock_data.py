import argparse
import csv
import io
import math
import os
import sys
import time
from datetime import datetime
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
MOCK_DATA_DIR = BACKEND_DIR / "mock-data"
DATA_DIR = BACKEND_DIR / "data"
SOURCE_PATH = MOCK_DATA_DIR / "fastestUpwardMoversMockData.csv"
OUTPUT_PATH = DATA_DIR / "fastestUpwardMoversRealTimeData.csv"
ONE_MINUTE_SOURCE_PATH = MOCK_DATA_DIR / "2026-12-5-1min_Mock.csv"
ONE_MINUTE_OUTPUT_PATH = DATA_DIR / "2026-12-5-1min_RealTime.csv"
TICKERS = (
    "ANT",
    "NVDA",
    "SMMT",
    "FRMI",
    "MSFT",
    "AAPL",
    "GOOGL",
    "TSLA",
    "ORCL",
    "MA",
    "OKLO",
    "AMZN",
    "META",
    "JPM",
)
ROWS_PER_SNAPSHOT = len(TICKERS)


def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open("r", encoding="utf-8", newline="") as csv_file:
        reader = csv.reader(csv_file)
        header = next(reader, None)
        if not header:
            raise ValueError(f"{path.name} has no CSV header.")

        rows: list[list[str]] = []
        for line_number, row in enumerate(reader, start=2):
            if len(row) != len(header):
                raise ValueError(
                    f"{path.name} has an invalid row on line {line_number}."
                )
            rows.append(row)
    return header, rows


def validate_snapshots(rows: list[list[str]], symbol_index: int, time_index: int) -> None:
    if len(rows) % ROWS_PER_SNAPSHOT:
        raise ValueError("The mock CSV does not end on a complete ticker snapshot.")

    for offset in range(0, len(rows), ROWS_PER_SNAPSHOT):
        snapshot = rows[offset : offset + ROWS_PER_SNAPSHOT]
        symbols = tuple(row[symbol_index] for row in snapshot)
        if symbols != TICKERS:
            raise ValueError(
                f"Mock snapshot {offset // ROWS_PER_SNAPSHOT + 1} must list tickers "
                "from ANT through JPM in the expected order."
            )
        if len({row[time_index] for row in snapshot}) != 1:
            raise ValueError(
                f"Mock snapshot {offset // ROWS_PER_SNAPSHOT + 1} has mixed timestamps."
            )


def get_resume_offset(
    source_rows: list[list[str]], output_rows: list[list[str]]
) -> int:
    if len(output_rows) % ROWS_PER_SNAPSHOT:
        raise ValueError(
            "The realtime CSV ends with a partial snapshot; fix it before restarting."
        )
    if len(output_rows) > len(source_rows):
        raise ValueError("The realtime CSV contains more rows than the mock CSV.")
    if output_rows != source_rows[: len(output_rows)]:
        raise ValueError(
            "The realtime CSV does not match the beginning of the mock CSV; "
            "refusing to append mismatched data."
        )
    return len(output_rows)


def append_snapshot(path: Path, rows: list[list[str]]) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(rows)
    snapshot_bytes = buffer.getvalue().encode("utf-8")

    with path.open("a+b") as csv_file:
        csv_file.seek(0, os.SEEK_END)
        if csv_file.tell():
            csv_file.seek(-1, os.SEEK_END)
            if csv_file.read(1) not in (b"\n", b"\r"):
                csv_file.write(b"\n")
        csv_file.write(snapshot_bytes)
        csv_file.flush()


def group_rows_by_timestamp(
    rows: list[list[str]], symbol_index: int, time_index: int
) -> list[list[list[str]]]:
    snapshots: list[list[list[str]]] = []
    current_snapshot: list[list[str]] = []
    current_timestamp = None
    seen_symbols: set[str] = set()

    for row in rows:
        try:
            timestamp = datetime.fromisoformat(row[time_index])
        except ValueError as error:
            raise ValueError("The one-minute mock CSV has an invalid timestamp.") from error

        if current_timestamp is not None and timestamp < current_timestamp:
            raise ValueError("The one-minute mock CSV must be sorted by timestamp.")
        if timestamp != current_timestamp:
            if current_snapshot:
                snapshots.append(current_snapshot)
            current_snapshot = []
            seen_symbols = set()
            current_timestamp = timestamp

        symbol = row[symbol_index]
        if symbol in seen_symbols:
            raise ValueError(
                f"The one-minute mock CSV repeats {symbol} at {timestamp.isoformat()}."
            )
        current_snapshot.append(row)
        seen_symbols.add(symbol)

    if current_snapshot:
        snapshots.append(current_snapshot)
    return snapshots


def get_minute_resume_offset(
    source_snapshots: list[list[list[str]]],
    output_rows: list[list[str]],
    symbol_index: int,
    time_index: int,
) -> int:
    output_snapshots = group_rows_by_timestamp(
        output_rows, symbol_index, time_index
    )
    if len(output_snapshots) > len(source_snapshots):
        raise ValueError(
            "The one-minute realtime CSV contains more snapshots than its mock CSV."
        )

    for index, snapshot in enumerate(output_snapshots):
        source_snapshot = source_snapshots[index]
        if snapshot == source_snapshot:
            continue
        if snapshot == source_snapshot[: len(snapshot)]:
            raise ValueError(
                "The one-minute realtime CSV ends with a partial snapshot; "
                "fix it before restarting."
            )
        raise ValueError(
            "The one-minute realtime CSV does not match the beginning of its "
            "mock CSV; refusing to append mismatched data."
        )
    return len(output_snapshots)


def ensure_output_file(path: Path, header: list[str]) -> None:
    try:
        with path.open("x", encoding="utf-8", newline="") as csv_file:
            csv.writer(csv_file, lineterminator="\n").writerow(header)
    except FileExistsError:
        return


def stream_mock_data(
    interval_seconds: float = 10,
) -> None:
    source_header, source_rows = read_csv(SOURCE_PATH)
    output_header, output_rows = read_csv(OUTPUT_PATH)

    if source_header != output_header:
        raise ValueError("The mock and realtime CSV headers do not match.")
    if "Symbol" not in source_header or "DateTime" not in source_header:
        raise ValueError("The CSV files must contain Symbol and DateTime columns.")

    symbol_index = source_header.index("Symbol")
    time_index = source_header.index("DateTime")
    validate_snapshots(source_rows, symbol_index, time_index)
    offset = get_resume_offset(source_rows, output_rows)

    minute_header, minute_source_rows = read_csv(ONE_MINUTE_SOURCE_PATH)
    if "Symbol" not in minute_header or "Datetime" not in minute_header:
        raise ValueError(
            "The one-minute mock CSV must contain Symbol and Datetime columns."
        )
    minute_symbol_index = minute_header.index("Symbol")
    minute_time_index = minute_header.index("Datetime")
    minute_snapshots = group_rows_by_timestamp(
        minute_source_rows, minute_symbol_index, minute_time_index
    )
    ensure_output_file(ONE_MINUTE_OUTPUT_PATH, minute_header)
    minute_output_header, minute_output_rows = read_csv(ONE_MINUTE_OUTPUT_PATH)
    if minute_header != minute_output_header:
        raise ValueError(
            "The one-minute mock and realtime CSV headers do not match."
        )
    minute_offset = get_minute_resume_offset(
        minute_snapshots,
        minute_output_rows,
        minute_symbol_index,
        minute_time_index,
    )

    if offset == len(source_rows) and minute_offset == len(minute_snapshots):
        print("All mock snapshots have already been written.")
        return

    remaining_snapshots = len(source_rows) // ROWS_PER_SNAPSHOT - offset // ROWS_PER_SNAPSHOT
    remaining_minutes = len(minute_snapshots) - minute_offset
    print(f"Fast-mover snapshots remaining: {remaining_snapshots}.")
    print(
        f"One-minute snapshots remaining: {remaining_minutes}."
    )
    print(
        f"Both feeds append every {interval_seconds:g} seconds. "
        "Press Ctrl+C to stop."
    )

    try:
        next_fast_snapshot = (
            time.monotonic() + interval_seconds
            if offset < len(source_rows)
            else None
        )
        next_minute_snapshot = (
            time.monotonic() + interval_seconds
            if minute_offset < len(minute_snapshots)
            else None
        )
        while next_fast_snapshot is not None or next_minute_snapshot is not None:
            deadlines = [
                deadline
                for deadline in (next_fast_snapshot, next_minute_snapshot)
                if deadline is not None
            ]
            time.sleep(max(0, min(deadlines) - time.monotonic()))
            now = time.monotonic()

            if next_fast_snapshot is not None and now >= next_fast_snapshot:
                snapshot = source_rows[offset : offset + ROWS_PER_SNAPSHOT]
                append_snapshot(OUTPUT_PATH, snapshot)
                offset += ROWS_PER_SNAPSHOT
                print(
                    f"Appended fast-mover snapshot "
                    f"{offset // ROWS_PER_SNAPSHOT} "
                    f"({snapshot[0][symbol_index]} through "
                    f"{snapshot[-1][symbol_index]})."
                )
                next_fast_snapshot = (
                    now + interval_seconds if offset < len(source_rows) else None
                )

            if next_minute_snapshot is not None and now >= next_minute_snapshot:
                snapshot = minute_snapshots[minute_offset]
                append_snapshot(ONE_MINUTE_OUTPUT_PATH, snapshot)
                minute_offset += 1
                print(
                    f"Appended one-minute snapshot {minute_offset} "
                    f"({snapshot[0][minute_time_index]})."
                )
                next_minute_snapshot = (
                    now + interval_seconds
                    if minute_offset < len(minute_snapshots)
                    else None
                )
    except KeyboardInterrupt:
        print("\nStopped; appended snapshots are preserved.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Append mock ticker snapshots to the realtime CSV."
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=10,
        help="seconds between snapshots in both feeds (default: 10)",
    )
    args = parser.parse_args()
    if not math.isfinite(args.interval) or args.interval <= 0:
        parser.error("--interval must be a finite number greater than zero.")
    try:
        stream_mock_data(args.interval)
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
