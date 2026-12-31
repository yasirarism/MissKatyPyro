"""
* @author        yasir <yasiramunandar@gmail.com>
* @projectName   MissKatyPyro
* Copyright @YasirPedia All rights reserved

Pengembalian memori ke OS dan pelaporan RSS berkala.

Python jarang mengembalikan memori yang sudah dibebaskan ke kernel: arenas
glibc tetap dipegang proses, jadi RSS naik terus walau objeknya sudah mati.
`gc.collect()` + `malloc_trim(0)` menutup celah itu, dan laporan berkala
memperlihatkan container mana yang tumbuh.
"""

import asyncio
import ctypes
import ctypes.util
import gc
import os
import sys
from logging import getLogger

LOGGER = getLogger("MissKaty")

DEFAULT_INTERVAL = int(os.getenv("MEM_WATCHDOG_INTERVAL", "300"))
SOFT_LIMIT_MB = int(os.getenv("MEM_WATCHDOG_LIMIT_MB", "0"))
TOP_CONTAINERS = int(os.getenv("MEM_WATCHDOG_TOP", "5"))

_libc = None


def rss_mb() -> float:
    """RSS proses ini dalam MB (0.0 kalau /proc tidak tersedia)."""
    try:
        with open("/proc/self/status", encoding="utf-8") as status:
            for line in status:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def _malloc_trim() -> bool:
    global _libc
    if not sys.platform.startswith("linux"):
        return False
    if _libc is None:
        try:
            _libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
        except OSError:
            _libc = False
    if not _libc:
        return False
    try:
        return bool(_libc.malloc_trim(0))
    except Exception:
        return False


def trim(full: bool = False) -> dict:
    """Buang siklus sampah lalu kembalikan arena bebas ke OS."""
    before = rss_mb()
    gc.collect(2 if full else 0)
    trimmed = _malloc_trim()
    after = rss_mb()
    return {
        "before": round(before, 1),
        "after": round(after, 1),
        "freed": round(before - after, 1),
        "trimmed": trimmed,
    }


def freeze_startup_objects():
    """Pindahkan objek hasil import ke generasi permanen.

    Objek yang hidup sampai akhir proses tidak perlu dipindai collector tiap
    siklus; membekukannya juga mengurangi salinan halaman.
    """
    gc.collect()
    gc.freeze()


def biggest_containers(limit: int = TOP_CONTAINERS) -> list:
    """dict/list/set level modul terbesar di paket misskaty.

    Struktur begini yang biasanya bocor: kuncinya id pesan/user dan tidak
    pernah dibersihkan, jadi tumbuh sepanjang umur proses.
    """
    found = []
    for name, module in list(sys.modules.items()):
        if not name.startswith("misskaty") or module is None:
            continue
        for attr, value in vars(module).items():
            if attr.startswith("__"):
                continue
            if isinstance(value, (dict, list, set)) and len(value):
                found.append((len(value), f"{name}.{attr}"))
    found.sort(reverse=True)
    return found[:limit]


def object_types(limit: int = 5) -> list:
    """Tipe objek terbanyak di heap — memperlihatkan objek apa yang menumpuk."""
    counts = {}
    for obj in gc.get_objects():
        name = type(obj).__name__
        counts[name] = counts.get(name, 0) + 1
    return sorted(counts.items(), key=lambda item: item[1], reverse=True)[:limit]


def peer_cache_size() -> int:
    """Jumlah peer yang dipegang cache Pyrogram (-1 kalau tidak tersedia)."""
    try:
        from misskaty import app

        return len(getattr(app, "_peer_cache", None) or {})
    except Exception:
        return -1


def async_task_count() -> int:
    try:
        return len(asyncio.all_tasks())
    except RuntimeError:
        return -1


async def memory_watchdog(interval: int | None = None):
    interval = interval or DEFAULT_INTERVAL
    if interval <= 0:
        return
    cycle = 0
    while True:
        await asyncio.sleep(interval)
        cycle += 1
        stats = trim()
        log = LOGGER.warning if SOFT_LIMIT_MB and stats["after"] > SOFT_LIMIT_MB else LOGGER.info
        log(
            "memory: rss=%sMB (freed %sMB, malloc_trim=%s, tasks=%s, peers=%s, cycle=%s)",
            stats["after"],
            stats["freed"],
            stats["trimmed"],
            async_task_count(),
            peer_cache_size(),
            cycle,
        )
        top = biggest_containers()
        if top:
            LOGGER.info(
                "memory: container terbesar -> %s",
                ", ".join(f"{name}={count}" for count, name in top),
            )
        LOGGER.info(
            "memory: objek terbanyak -> %s",
            ", ".join(f"{name}={count}" for name, count in object_types()),
        )
