"""
Router: System Status (/system-status)
Shows CPU, RAM, real filesystem usage, Docker volume sizes, and InfluxDB health.

Disk section:
  - "Real filesystems": deduplicated by device — no bind-mount noise.
  - "Docker volumes": queried via the Docker Engine API through the Unix socket
    /var/run/docker.sock (mounted read-only in docker-compose.yml).
    Endpoint: GET /system/df  →  .Volumes[].UsageData.Size
    This requires no elevated permissions on the host filesystem.
    If the socket is unavailable a graceful fallback message is shown.
"""
from __future__ import annotations

import logging
import os
import shutil
from datetime import datetime, timezone

import httpx
import psutil
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_operatore
from config import settings

log = logging.getLogger("api.system_status")
router = APIRouter(prefix="/system-status", tags=["system_status"])
templates = Jinja2Templates(directory="templates")

_DOCKER_SOCKET = "unix:///var/run/docker.sock"
_REAL_FS = {"ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "ntfs", "vfat", "exfat", "apfs"}


def _fmt(b: int) -> str:
    for u in ("B", "KB", "MB", "GB", "TB"):
        if b < 1024:
            return f"{b:.1f} {u}"
        b //= 1024
    return f"{b:.1f} PB"


def _real_filesystems() -> list[dict]:
    """
    One entry per unique block device — no Docker bind-mount duplicates.
    psutil.disk_partitions() returns a row for every mount point, which means
    every bind-mounted directory inside the container shows up with the same
    device and identical numbers.  We deduplicate on part.device and only keep
    the first (shortest) mount point for each physical device.
    """
    seen: set[str] = set()
    result: list[dict] = []
    for part in psutil.disk_partitions(all=True):
        if part.fstype not in _REAL_FS:
            continue
        if part.device in seen:
            continue
        seen.add(part.device)
        try:
            u = shutil.disk_usage(part.mountpoint)
            pct = round(u.used / u.total * 100, 1) if u.total else 0
            result.append({
                "mountpoint": part.mountpoint,
                "device":     part.device,
                "total":      _fmt(u.total),
                "used":       _fmt(u.used),
                "free":       _fmt(u.free),
                "pct":        pct,
            })
        except (PermissionError, OSError):
            pass
    return result


async def _docker_volumes() -> tuple[list[dict], str | None]:
    """
    Query Docker Engine API via Unix socket: GET /system/df
    Returns (volumes_list, error_message).

    The /system/df endpoint is the same one used internally by `docker system df`.
    It returns UsageData.Size for each named volume — no host filesystem access needed.

    Requires /var/run/docker.sock to be mounted read-only in docker-compose.yml:
        volumes:
          - /var/run/docker.sock:/var/run/docker.sock:ro

    UsageData.Size == -1 means Docker has not yet computed the size for that volume
    (happens for volumes with RefCount == 0, i.e. not currently mounted by any
    container).  We treat -1 as 0 and mark them as "—" in the template.
    """
    try:
        transport = httpx.AsyncHTTPTransport(uds="/var/run/docker.sock")
        async with httpx.AsyncClient(transport=transport, timeout=8.0) as client:
            r = await client.get("http://docker/system/df")

        if r.status_code != 200:
            return [], f"Docker API HTTP {r.status_code}"

        data = r.json()
        vols: list[dict] = []
        for v in data.get("Volumes", []):
            usage      = v.get("UsageData") or {}
            size_bytes = usage.get("Size", -1)
            computed   = size_bytes >= 0
            if size_bytes < 0:
                size_bytes = 0
            vols.append({
                "name":      v.get("Name", "?"),
                "size":      _fmt(size_bytes) if computed else "—",
                "bytes":     size_bytes,
                "ref_count": usage.get("RefCount", 0),
                "computed":  computed,
            })

        vols.sort(key=lambda v: v["bytes"], reverse=True)
        return vols, None

    except FileNotFoundError:
        return [], "Socket /var/run/docker.sock non trovato — aggiungere il bind mount in docker-compose.yml"
    except Exception as exc:
        log.warning("docker_volumes error: %s", exc)
        return [], str(exc)[:120]


async def _influx_ping() -> dict:
    try:
        async with httpx.AsyncClient(timeout=3.0) as c:
            r = await c.get(f"{settings.influxdb_url}/ping")
        if r.status_code == 204:
            return {"ok": True,
                    "version": r.headers.get("X-Influxdb-Version", "?"),
                    "msg": "Operativo"}
        return {"ok": False, "version": "?", "msg": f"HTTP {r.status_code}"}
    except Exception as e:
        return {"ok": False, "version": "?", "msg": str(e)[:80]}


async def _last_nmea() -> str | None:
    flux = (
        f'from(bucket:"{settings.influxdb_bucket_live}")'
        '|>range(start:-24h)|>last()|>keep(columns:["_time"])'
        '|>sort(columns:["_time"],desc:true)|>limit(n:1)'
    )
    try:
        async with httpx.AsyncClient(timeout=5.0) as c:
            r = await c.post(
                f"{settings.influxdb_url}/api/v2/query",
                params={"org": settings.influxdb_org},
                headers={
                    "Authorization": f"Token {settings.influxdb_token}",
                    "Content-Type": "application/vnd.flux",
                    "Accept": "application/csv",
                },
                content=flux.encode(),
            )
        if r.status_code == 200:
            for line in r.text.splitlines():
                p = line.split(",")
                if len(p) >= 4 and p[3] and p[3] != "_time":
                    return p[3]
    except Exception:
        pass
    return None


@router.get("", response_class=HTMLResponse)
async def system_status(request: Request, user=Depends(require_operatore)):
    cpu_pct              = psutil.cpu_percent(interval=0.5)
    mem                  = psutil.virtual_memory()
    load1, load5, load15 = os.getloadavg()
    influx               = await _influx_ping()
    last_nmea            = await _last_nmea()
    disks                = _real_filesystems()
    docker_vols, vol_err = await _docker_volumes()

    lang = get_lang(request)
    t    = make_t(lang)

    return templates.TemplateResponse("system_status/index.html", {
        "request":     request,
        "t":           t,
        "lang":        lang,
        "user":        user,
        "cpu_pct":     cpu_pct,
        "load1":       round(load1, 2),
        "load5":       round(load5, 2),
        "load15":      round(load15, 2),
        "mem_total":   _fmt(mem.total),
        "mem_used":    _fmt(mem.used),
        "mem_pct":     mem.percent,
        "disks":       disks,
        "docker_vols": docker_vols,
        "vol_err":     vol_err,
        "influx":      influx,
        "influx_url":  settings.influxdb_url,
        "last_nmea":   last_nmea,
        "proc_count":  len(psutil.pids()),
        "now":         datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
    })
