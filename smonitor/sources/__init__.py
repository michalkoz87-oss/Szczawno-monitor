from .base import Source
from .generic import PORTALS, GenericPortal
from .olx import Olx
from .otodom import Otodom

ALL = ["otodom", "olx", *PORTALS.keys()]


def build_sources(fetcher, cfg) -> list[Source]:
    enabled = cfg.get("zrodla", {})
    out: list[Source] = []
    for name in ALL:
        if not enabled.get(name, True):
            continue
        if name == "otodom":
            out.append(Otodom(fetcher, cfg))
        elif name == "olx":
            out.append(Olx(fetcher, cfg))
        else:
            out.append(GenericPortal(fetcher, cfg, name))
    return out
