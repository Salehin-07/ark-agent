"""Optional self-ping so a free host does not put the service to sleep after 15 idle minutes.

Hits ``<public url>/healthz`` every ``ARK_KEEPALIVE_INTERVAL`` seconds (default 600). On by default only on Render; set
``ARK_KEEPALIVE=1`` and ``ARK_PUBLIC_URL`` elsewhere. One tiny request per interval: free of cost in CPU and memory.
"""
import threading
import time

from . import config

_started = False


def _loop(url):
    import requests
    while True:
        time.sleep(config.KEEPALIVE_INTERVAL)
        try:
            requests.get(url + "/healthz", timeout=15)
        except requests.RequestException:
            pass


def start():
    global _started
    url = config.public_url()
    if _started or not config.KEEPALIVE or not url:
        return False
    _started = True
    threading.Thread(target=_loop, args=(url,), daemon=True, name="ark-keepalive").start()
    return True
