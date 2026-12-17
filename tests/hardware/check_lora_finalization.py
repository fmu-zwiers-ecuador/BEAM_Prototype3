"""Two-radio bench check that LoRa finalization recovers from a lost END or END_ACK.

Usage (two non-deployed RFM9x Pis, disposable data only):

  supervisor$ sudo systemctl stop lora-supervisor-receive.service
  supervisor$ python3 tests/hardware/check_lora_finalization.py supervisor --drop-first-end-ack
  node$       python3 tests/hardware/check_lora_finalization.py node --drop-first-end \
                  --dir /home/pi/lora-bench/data --storage /home/pi/lora-bench/storage

Each role runs the real sender or receiver main() with its radio wrapped in a
proxy that silently drops the chosen packets instead of transmitting them, then
prints how many packets of each type were sent and dropped. Arguments after the
role's own flags are passed to node_send.py (--dir, --storage, --limit, ...).

--drop-first-end      node: drop the first END transmission
--drop-first-end-ack  supervisor: drop the first END_ACK burst (all ACK_REPEATS copies)

Expected: the node retries END, receives END_ACK "ok", exits 0 and deletes the
fixture; the supervisor logs a duplicate END and holds exactly one output file.
Stop the supervisor with Ctrl+C to print its counts, then restart the service.
"""

import argparse
import json
import sys
from collections import Counter


class DroppingRadio:
    """Wraps an RFM9x radio and drops the first `drops[type]` packets of a type."""

    def __init__(self, radio, drops):
        self._radio = radio
        self._drops = dict(drops)
        self.sent = Counter()
        self.dropped = Counter()

    def send(self, packet, **kwargs):
        try:
            kind = json.loads(bytes(packet).decode()).get("type", "?")
        except (ValueError, AttributeError):
            kind = "?"
        if self._drops.get(kind, 0) > 0:
            self._drops[kind] -= 1
            self.dropped[kind] += 1
            print(f"[check_lora_finalization] DROPPED outgoing {kind}", flush=True)
            return True
        self.sent[kind] += 1
        return self._radio.send(packet, **kwargs)

    def __getattr__(self, name):
        return getattr(self._radio, name)

    def summary(self):
        return f"sent={dict(self.sent)} dropped={dict(self.dropped)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("role", choices=["node", "supervisor"])
    parser.add_argument("--drop-first-end", action="store_true")
    parser.add_argument("--drop-first-end-ack", action="store_true")
    args, rest = parser.parse_known_args()

    if args.role == "node":
        from beamnode.transport.lora import node_send as module

        drops = {"END": 1 if args.drop_first_end else 0}
        # node_send.main() parses its own arguments.
        sys.argv = [module.__file__, *rest]
    else:
        from beamnode.transport.lora import supervisor_receive as module

        if rest:
            parser.error(f"unexpected supervisor arguments: {rest}")
        drops = {"END_ACK": module.ACK_REPEATS if args.drop_first_end_ack else 0}

    radio = DroppingRadio(module.create_radio(), drops)
    module.rfm9x = radio
    code = 0
    try:
        code = module.main() or 0
    except KeyboardInterrupt:
        pass
    finally:
        print(f"[check_lora_finalization] {args.role}: {radio.summary()}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
