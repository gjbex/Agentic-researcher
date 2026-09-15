"""Deterministic finite-difference program shared by local and DVC fixtures."""

from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
import tempfile
import time
import tomllib
import zlib
from pathlib import Path

_EVALUATION_POINT = 0.5
_STEP_SIZES = (0.1, 0.05, 0.025, 0.0125, 0.00625)


def _centered_difference(point: float, step_size: float) -> float:
    return (math.sin(point + step_size) - math.sin(point - step_size)) / (
        2.0 * step_size
    )


def _convergent_metrics(
    point: float, reference: float, step_sizes: tuple[float, ...]
) -> dict[str, object]:
    approximations = tuple(
        _centered_difference(point, step_size) for step_size in step_sizes
    )
    errors = tuple(abs(value - reference) for value in approximations)
    orders = tuple(
        math.log2(previous / current) for previous, current in zip(errors, errors[1:])
    )
    return {
        "absolute_errors": errors,
        "analytic_derivative": reference,
        "approximations": approximations,
        "evaluation_point": point,
        "mode": "centered-difference",
        "observed_orders": orders,
        "schema_version": 1,
        "step_sizes": step_sizes,
    }


def _inconsistent_metrics(
    point: float, reference: float, step_sizes: tuple[float, ...]
) -> dict[str, object]:
    errors = step_sizes
    return {
        "absolute_errors": errors,
        "analytic_derivative": reference,
        "approximations": tuple(reference + error for error in errors),
        "evaluation_point": point,
        "mode": "controlled-first-order",
        "observed_orders": tuple(
            math.log2(previous / current)
            for previous, current in zip(errors, errors[1:])
        ),
        "schema_version": 1,
        "step_sizes": step_sizes,
    }


def _write_bytes_atomically(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = stream.name
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def _write_json_atomically(path: Path, value: dict[str, object]) -> None:
    payload = (
        json.dumps(
            value,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    _write_bytes_atomically(path, payload)


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    body = kind + payload
    return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))


def _write_plot(path: Path, errors: tuple[float, ...]) -> None:
    """Write a tiny deterministic PNG showing the decreasing error sequence."""
    width, height = 80, 50
    pixels = [bytearray([255, 255, 255] * width) for _ in range(height)]
    scaled = tuple(math.log10(value) for value in errors)
    lower, upper = min(scaled), max(scaled)
    for index, value in enumerate(scaled):
        x = 5 + round(index * (width - 11) / (len(scaled) - 1))
        y = 5 + round((upper - value) * (height - 11) / (upper - lower))
        for offset_x, offset_y in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
            position = (x + offset_x) * 3
            pixels[y + offset_y][position : position + 3] = b"\x1f\x77\xb4"
    scanlines = b"".join(b"\x00" + row for row in pixels)
    payload = b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            _png_chunk(
                b"IHDR",
                struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0),
            ),
            _png_chunk(b"IDAT", zlib.compress(scanlines, level=9)),
            _png_chunk(b"IEND", b""),
        )
    )
    _write_bytes_atomically(path, payload)


def _scientific_inputs(arguments) -> tuple[float, float, tuple[float, ...]]:
    point = _EVALUATION_POINT
    reference = math.cos(point)
    first_step = _STEP_SIZES[0]
    if arguments.reference_input is not None:
        value = json.loads(arguments.reference_input.read_text(encoding="utf-8"))
        expected_fields = {
            "analytic_derivative",
            "evaluation_point",
            "schema_version",
        }
        if set(value) != expected_fields:
            raise ValueError("the analytic reference has unexpected fields")
        if value["schema_version"] != 1:
            raise ValueError("the analytic reference schema version is unsupported")
        point = float(value["evaluation_point"])
        reference = float(value["analytic_derivative"])
    if arguments.params is not None:
        with arguments.params.open("rb") as stream:
            value = tomllib.load(stream)
        if set(value) != {"simulation"} or set(value["simulation"]) != {"step_size"}:
            raise ValueError("params.toml must contain only simulation.step_size")
        first_step = float(value["simulation"]["step_size"])
    if not all(math.isfinite(item) for item in (point, reference, first_step)):
        raise ValueError("scientific inputs must be finite")
    if first_step <= 0:
        raise ValueError("simulation.step_size must be positive")
    return point, reference, tuple(first_step / (2**index) for index in range(5))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        required=True,
        choices=("convergent", "inconsistent", "process-failure", "sleep"),
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--params", type=Path)
    parser.add_argument("--plot-output", type=Path)
    parser.add_argument("--reference-input", type=Path)
    parser.add_argument("--sleep-seconds", type=float, default=30.0)
    return parser


def main(argv: tuple[str, ...] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if arguments.mode == "process-failure":
        print("controlled process failure before output creation", file=sys.stderr)
        return 7
    if arguments.mode == "sleep":
        if not math.isfinite(arguments.sleep_seconds) or arguments.sleep_seconds <= 0:
            _parser().error("--sleep-seconds must be a positive finite number")
        print("waiting for timeout or cancellation", flush=True)
        time.sleep(arguments.sleep_seconds)

    point, reference, step_sizes = _scientific_inputs(arguments)
    metrics = (
        _inconsistent_metrics(point, reference, step_sizes)
        if arguments.mode == "inconsistent"
        else _convergent_metrics(point, reference, step_sizes)
    )
    _write_json_atomically(arguments.output, metrics)
    if arguments.plot_output is not None:
        _write_plot(arguments.plot_output, metrics["absolute_errors"])
    print(f"wrote {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
