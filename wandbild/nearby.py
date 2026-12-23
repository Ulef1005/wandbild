"""Ask the home network which devices of a kind are there (SSDP, the search that TVs and speakers answer).

One question goes to a multicast address, and every device of the kind may answer. Any device in the network can send
such an answer, so nothing in it is believed: only the address that the packet came from is used, only when it is one of
a home network, and never the LOCATION the text names. The search asks; it changes nothing on any device.

Multicast does not leave the network of a Docker container, so from there usually nothing is found.
"""
import ipaddress
import logging
import socket
from time import monotonic

log = logging.getLogger(__name__)

GROUP = ("239.255.255.250", 1900)
LONGEST = 4096  # bytes of an answer that are read
_HOME = [ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def _at_home(address: str) -> bool:
    try:
        return any(ipaddress.ip_address(address) in net for net in _HOME)
    except ValueError:
        return False


def addresses(*kinds: str, seconds: float = 3, most: int = 8) -> list[str]:
    """The addresses of the devices that say they are one of `kinds`, in the order they answered: at most `most`."""
    found: list[str] = []
    end = monotonic() + seconds
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as ask:
            ask.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            for kind in kinds * 2:  # twice, because a packet can get lost
                ask.sendto(f'M-SEARCH * HTTP/1.1\r\nHOST: {GROUP[0]}:{GROUP[1]}\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: {kind}\r\n\r\n'.encode(), GROUP)
            while len(found) < most and (left := end - monotonic()) > 0:
                ask.settimeout(left)
                answer, sender = ask.recvfrom(LONGEST)
                first, *lines = answer.decode("latin-1").splitlines() or [""]
                says = {line.partition(":")[2].strip() for line in lines if line[:3].lower() == "st:"}
                if first.startswith("HTTP/1.1 200") and says & set(kinds) and _at_home(sender[0]) and sender[0] not in found:
                    found.append(sender[0])
    except TimeoutError:
        pass
    except OSError as error:  # no network, or one that does not allow the question
        log.info("the home network could not be searched: %s", error)
    return found
