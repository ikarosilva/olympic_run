"""Country flags for the race table, by NOC code.

PNGs live in la2028/assets/flags (flag-icons, MIT). An unknown NOC has no flag:
the table then shows the name without one, never a wrong flag.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

FLAG_DIR = Path(__file__).resolve().parent / "assets" / "flags"

NOC_TO_ISO = {
 "ALB":"al","ALG":"dz","AND":"ad","ARG":"ar","ARM":"am","ASA":"as","AUS":"au","AUT":"at","AZE":"az",
 "BAH":"bs","BAN":"bd","BAR":"bb","BEL":"be","BIH":"ba","BLR":"by","BOT":"bw","BRA":"br","BRN":"bh","BUL":"bg",
 "CAN":"ca","CHI":"cl","CHN":"cn","CIV":"ci","CMR":"cm","COK":"ck","COL":"co","CRC":"cr","CRO":"hr","CUB":"cu",
 "CYP":"cy","CZE":"cz","DEN":"dk","DOM":"do","ECU":"ec","EGY":"eg","ESA":"sv","ESP":"es","EST":"ee","FIJ":"fj",
 "FIN":"fi","FRA":"fr","GAM":"gm","GBR":"gb","GEO":"ge","GER":"de","GHA":"gh","GRE":"gr","GUA":"gt","GUM":"gu",
 "HKG":"hk","HON":"hn","HUN":"hu","INA":"id","IND":"in","IRI":"ir","IRL":"ie","IRQ":"iq","ISL":"is","ISR":"il",
 "ITA":"it","JAM":"jm","JOR":"jo","JPN":"jp","KAZ":"kz","KEN":"ke","KGZ":"kg","KIR":"ki","KOR":"kr","KOS":"xk",
 "KSA":"sa","KUW":"kw","LAT":"lv","LBN":"lb","LBR":"lr","LIE":"li","LTU":"lt","LUX":"lu","MAD":"mg","MAR":"ma",
 "MAS":"my","MAW":"mw","MDA":"md","MDV":"mv","MEX":"mx","MGL":"mn","MKD":"mk","MLT":"mt","MNE":"me","MON":"mc",
 "MOZ":"mz","MRI":"mu","NAM":"na","NCA":"ni","NED":"nl","NEP":"np","NGR":"ng","NOR":"no","NZL":"nz","OMA":"om",
 "PAK":"pk","PAN":"pa","PAR":"py","PER":"pe","PHI":"ph","PNG":"pg","POL":"pl","POR":"pt","PUR":"pr","QAT":"qa",
 "ROU":"ro","RSA":"za","RUS":"ru","RWA":"rw","SAM":"ws","SEN":"sn","SEY":"sc","SGP":"sg","SLE":"sl","SLO":"si",
 "SMR":"sm","SOL":"sb","SRB":"rs","SRI":"lk","SUI":"ch","SVK":"sk","SWE":"se","SYR":"sy","TAN":"tz","TGA":"to",
 "THA":"th","TPE":"tw","TTO":"tt","TUN":"tn","TUR":"tr","TUV":"tv","UAE":"ae","UGA":"ug","UKR":"ua","URU":"uy",
 "USA":"us","UZB":"uz","VAN":"vu","VEN":"ve","VIE":"vn","ZAM":"zm","ZIM":"zw",
}


def flag_path(noc: str | None) -> Path | None:
    iso = NOC_TO_ISO.get(str(noc or "").upper())
    if iso is None:
        return None
    path = FLAG_DIR / f"{iso}.png"
    return path if path.exists() else None


@lru_cache(maxsize=None)
def flag_image(noc: str | None):
    """RGBA array for the NOC's flag, or None."""
    path = flag_path(noc)
    if path is None:
        return None
    import matplotlib.image as mpimg

    return mpimg.imread(path)
