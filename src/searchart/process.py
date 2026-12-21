"""bronze → silver → gold over the window, slot by slot in time order."""

import logging
from collections import Counter
from datetime import datetime
from pathlib import Path

from searchart.fetch import SLOT, slots, stamp
from searchart.gold import gold_slot, processed_slots
from searchart.silver import silver_slot

log = logging.getLogger("searchart.process")
dedup_log = logging.getLogger("searchart.dedup")


def process_window(start: datetime, end: datetime, data_dir: Path) -> dict:
    """Run silver then gold on every slot of [start, end) not processed yet; return the totals."""
    done = processed_slots(data_dir)
    todo = list(slots(start, end))
    n_done = sum(stamp(t) in done for t in todo)
    log.info("%d slots, %d already processed, %d to process", len(todo), n_done, len(todo) - n_done)
    totals, dropped, n_slots, skipped, day = Counter(), Counter(), 0, 0, Counter()
    for t in todo:
        n_slots += 1
        if stamp(t) in done:
            skipped += 1
            continue
        s = silver_slot(t, data_dir)
        g = gold_slot(t, data_dir)
        dropped.update(s["dropped"])
        counts = {k: s[k] for k in ("read", "kept", "joined")} | {k: g[k] for k in ("documents", "copies", "seen_again")}
        totals.update(counts)
        day.update(counts | {"slots": 1})
        if t == todo[-1] or (t + SLOT).date() != t.date():
            log.info("%s: %d slots, %d articles kept, join rate %.0f%%", t.date(), day["slots"], day["kept"],
                     100 * day["joined"] / max(day["kept"], 1))
            dedup_log.info("%s: %d documents, copy share %.0f%%, %d URLs seen again", t.date(), day["documents"],
                           100 * day["copies"] / max(day["documents"], 1), day["seen_again"])
            day = Counter()
    return {
        "slots": n_slots,
        "skipped": skipped,
        **{k: totals[k] for k in ("read", "kept", "joined", "documents", "copies", "seen_again")},
        "dropped": dict(dropped),
        "join_rate": round(totals["joined"] / totals["kept"], 3) if totals["kept"] else 0.0,
        "copy_share": round(totals["copies"] / totals["documents"], 3) if totals["documents"] else 0.0,
    }
