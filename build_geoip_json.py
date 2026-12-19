#!/usr/bin/env python3
"""Build AS209242 GeoIP dataset into as209242-countries.json at repo root."""

from __future__ import annotations

import io
import ipaddress
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import geoip2.database

SOURCE_URL = (
    "https://raw.githubusercontent.com/ipverse/as-ip-blocks/"
    "refs/heads/master/as/209242/aggregated.json"
)
GEOIP_DB_URL = (
    "https://github.com/P3TERX/GeoLite.mmdb/raw/download/GeoLite2-Country.mmdb"
)

ROOT_DIR = Path(__file__).resolve().parent
OUT_FILE = ROOT_DIR / "as209242-countries.json"


def iso_to_flag(iso_code: str | None) -> str:
    if not iso_code or len(iso_code) != 2:
        return ""
    code = iso_code.upper()
    return "".join(chr(127397 + ord(ch)) for ch in code)


def download_bytes(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "as209242-geoip-builder/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def main() -> None:
    print(f"Downloading prefixes from {SOURCE_URL} ...")
    payload = json.loads(download_bytes(SOURCE_URL, timeout=30).decode("utf-8"))

    prefixes = (
        payload.get("prefixes", {}).get("ipv4")
        or payload.get("subnets", {}).get("ipv4")
        or []
    )
    if not prefixes:
        raise RuntimeError("Missing prefixes.ipv4 array in aggregated.json")

    print(f"Downloading GeoLite2-Country.mmdb in memory from {GEOIP_DB_URL} ...")
    mmdb_bytes = download_bytes(GEOIP_DB_URL, timeout=120)
    if len(mmdb_bytes) < 1024:
        raise RuntimeError("Downloaded GeoLite2-Country.mmdb looks invalid/empty")

    reader = geoip2.database.Reader(io.BytesIO(mmdb_bytes))
    items: list[dict] = []

    try:
        for raw_cidr in prefixes:
            net = ipaddress.ip_network(str(raw_cidr).strip(), strict=False)
            probe_ip = (
                str(net.network_address + 1)
                if net.num_addresses > 2
                else str(net.network_address)
            )

            iso_code: str | None = None
            country_en = "Unknown"
            country_ru = "Unknown"

            try:
                rec = reader.country(probe_ip)
                iso_code = rec.country.iso_code
                names = rec.country.names or {}
                country_en = names.get("en") or iso_code or "Unknown"
                country_ru = names.get("ru") or country_en
            except Exception:
                iso_code = None

            flag = iso_to_flag(iso_code)
            country_label = f"{flag} {country_en}".strip() if iso_code else "Unknown"

            items.append({
                "cidr": str(net),
                "start": str(net.network_address),
                "end": str(net.broadcast_address),
                "count": net.num_addresses,
                "iso": iso_code or "ZZ",
                "flag": flag,
                "country": country_label,
                "country_en": country_en,
                "country_ru": country_ru,
            })
    finally:
        reader.close()
        del mmdb_bytes

    items.sort(
        key=lambda r: tuple(int(p) for p in r["cidr"].split("/")[0].split("."))
    )

    dataset = {
        "asn": 209242,
        "source": SOURCE_URL,
        "geoip_source": GEOIP_DB_URL,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_subnets": len(items),
        "total_ips": sum(r["count"] for r in items),
        "items": items,
    }

    tmp_file = OUT_FILE.with_suffix(".json.tmp")
    with tmp_file.open("w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp_file, OUT_FILE)

    print(
        f"Saved {len(items)} subnets ({dataset['total_ips']} IPs) -> {OUT_FILE}"
    )


if __name__ == "__main__":
    main()