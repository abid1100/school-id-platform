"""Run from the project root: python -B -m studio_desktop.make_fixture"""

import json

from shootmatch.engine import assign


def main():
    windows = [
        {"roll": 1, "start_ms": 100, "end_ms": 200},
        {"roll": 2, "start_ms": 200, "end_ms": 300},
        {"roll": 3, "start_ms": 400, "end_ms": 500},
    ]
    frames = [
        {"id": "E", "time_ms": 510},
        {"id": "B", "time_ms": 160},
        {"id": "C", "time_ms": 200},
        {"id": "A", "time_ms": 120},
        {"id": "D", "time_ms": 240},
    ]
    print(json.dumps(assign(windows, frames), indent=2))


if __name__ == "__main__":
    main()
