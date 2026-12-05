"""Network information for connecting other devices to this server."""

import ipaddress
import socket

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/network", tags=["network"])

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def local_ipv4_addresses() -> list[str]:
    """Return non-loopback IPv4 addresses this machine can be reached on.

    The default-route address comes first because it is the one other devices
    on the local network are most likely to reach. A UDP socket reports the
    kernel's chosen source address without sending any packets.
    """
    candidates: list[str] = []

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            # TEST-NET-1 address: no packet is sent for an unconnected UDP
            # socket, the kernel only resolves the route and source address.
            sock.connect(("192.0.2.1", 80))
            candidates.append(sock.getsockname()[0])
    except OSError:
        pass

    try:
        infos = socket.getaddrinfo(
            socket.gethostname(), None, family=socket.AF_INET, type=socket.SOCK_STREAM
        )
    except OSError:
        infos = []
    candidates.extend(info[4][0] for info in infos)

    addresses: list[str] = []
    for candidate in candidates:
        try:
            address = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if (
            address.version != 4
            or address.is_loopback
            or address.is_unspecified
            or address.is_link_local
        ):
            continue
        text = str(address)
        if text not in addresses:
            addresses.append(text)
    return addresses


def _format_url(scheme: str, host: str, port: int) -> str:
    """Build a browser URL, omitting the port when it is the scheme default."""
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


@router.get("/info")
def get_network_info(request: Request) -> dict:
    """Return the URLs other devices on the network can use."""
    scheme = request.url.scheme
    port = request.url.port or (443 if scheme == "https" else 80)
    hostname = request.url.hostname or ""
    served_on_loopback = hostname in _LOOPBACK_HOSTS
    if not served_on_loopback:
        try:
            served_on_loopback = ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            pass

    addresses = local_ipv4_addresses()
    urls = [_format_url(scheme, address, port) for address in addresses]

    return {
        "hostname": socket.gethostname(),
        "port": port,
        "urls": urls,
        "primary_url": urls[0] if urls else None,
        "served_on_loopback": served_on_loopback,
    }
