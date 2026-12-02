"""Configuration for the Yad2 Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT         port the API listens on (default 8000)
    YAD2_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                 (default: none, requests go out from your own connection).
                 Your own connection works from Israel, the US and Germany.
                 Yad2 sits behind Radware Bot Manager, which answers HTTP 403
                 in some countries (India was refused): from there, set this
                 to a datacenter proxy in Israel or the US. Yad2 also rations
                 sellers' phones by address (about 16 in a few minutes): a
                 rotating proxy here keeps the phones coming at volume.
    CACHE        0 fetches anew on every call (default 1: an answer is kept in memory for
                 a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

YAD2_PROXY = os.environ.get("YAD2_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
YAD2_CONTACTS = True
YAD2_EXIT = YAD2_PROXY      # the exit every session leaves through: your proxy, or direct
YAD2_CONTACT_EXIT = YAD2_PROXY      # the service's 'datacenter:il' exit: in a direct run, your proxy, or direct
