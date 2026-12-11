import argparse
import json
import sys
from pathlib import Path

from codesettle.contracts import Fault, encode
from codesettle.httpd import CounterHTTP
from codesettle.station import ACTIONS, Station
from codesettle.workload import bench, demo, fuzz


def parser():
    root = argparse.ArgumentParser(prog="codesettle")
    root.add_argument("--db", default="var/training.sqlite")
    subs = root.add_subparsers(dest="action", required=True)
    for action in sorted(ACTIONS):
        child = subs.add_parser(action)
        child.add_argument("body", help="JSON object, @path, or - for standard input")
    server = subs.add_parser("serve")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=23131)
    subs.add_parser("demo")
    timing = subs.add_parser("bench")
    timing.add_argument("--count", type=int, default=128)
    timing.add_argument("--runs", type=int, default=5)
    replay = subs.add_parser("fuzz")
    replay.add_argument("--seed", type=int, default=731)
    replay.add_argument("--rounds", type=int, default=50)
    return root


def document(value):
    if value == "-":
        return json.load(sys.stdin)
    if value.startswith("@"):
        return json.loads(Path(value[1:]).read_text(encoding="utf-8"))
    return json.loads(value)


def main():
    args = parser().parse_args()
    try:
        if args.action == "demo":
            print(encode(demo()))
        elif args.action == "bench":
            print(encode(bench(args.count, args.runs)))
        elif args.action == "fuzz":
            result = fuzz(args.seed, args.rounds)
            print(encode(result))
            return int(result["mismatch"] is not None)
        else:
            station = Station(args.db)
            try:
                if args.action == "serve":
                    with CounterHTTP(args.host, args.port, station) as server:
                        print(encode({"port": server.server_port}), flush=True)
                        server.serve_forever()
                else:
                    print(encode(station.dispatch(args.action, document(args.body))))
            finally:
                station.close()
    except Fault as exc:
        print(encode(exc.payload()), file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(encode({"error": "input", "detail": str(exc)}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
