"""bronze → silver → gold over the window, slot by slot in time order."""

from collections import Counter
from datetime import datetime
from pathlib import Path

from searchart.fetch import slots, stamp
from searchart.gold import gold_slot, processed_slots
from searchart.silver import silver_slot


def process_window(start: datetime, end: datetime, data_dir: Path) -> dict:
    """Run silver then gold on every slot of [start, end) not processed yet; return the totals."""
    done = processed_slots(data_dir)
    totals, dropped, n_slots, skipped = Counter(), Counter(), 0, 0
    for t in slots(start, end):
        n_slots += 1
        if stamp(t) in done:
            skipped += 1
            continue
        s = silver_slot(t, data_dir)
        g = gold_slot(t, data_dir)
        dropped.update(s["dropped"])
        totals.update({k: s[k] for k in ("read", "kept", "joined")})
        totals.update({k: g[k] for k in ("documents", "copies", "seen_again")})
    return {
        "slots": n_slots,
        "skipped": skipped,
        **{k: totals[k] for k in ("read", "kept", "joined", "documents", "copies", "seen_again")},
        "dropped": dict(dropped),
        "join_rate": round(totals["joined"] / totals["kept"], 3) if totals["kept"] else 0.0,
        "copy_share": round(totals["copies"] / totals["documents"], 3) if totals["documents"] else 0.0,
    }
