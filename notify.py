"""Notifications through ntfy (https://ntfy.sh): "you have messages", for phones whose app is closed.

Izmir posts one fixed text to a topic on an ntfy server; the ntfy app on the phone shows it. Settings are per
profile (.env), set with `hermes izmir ntfy`. Spec: docs/chapters/notifications.md.

Hardened here:
- Fixed content: title, text and icon are the constants below. Nothing from a chat, a model, a file, a profile or a
  device is ever put into a notification, so there is nothing to inject through.
- Checked settings: the server address is scheme, host and port only (URL_RE: no path, query or user part), the
  topic follows ntfy's own rule (TOPIC_RE), and the accounts are visible ASCII (PLAIN_RE: no line break can add an
  HTTP header). Settings of any other form send nothing (read()).
- Fixed request: one POST to <address>/<topic>, redirects are not followed, 10 s at most, no proxy from the
  environment, and no failure reaches a chat (publish()).
- Least rights: Izmir's ntfy account only writes, the phones' account only reads; phones are given the phones'
  account only, never Izmir's (app_details()).
- A paired phone reads the phones' account over its signed, pinned connection (server.py: notifications).

Accepted risk: someone who controls the Hermes machine has Izmir's ntfy account and can send any notification, or
stop them. That is accepted: with the machine they also have Hermes, its keys and every chat, which is far worse,
and no notification setting can protect against it.
"""

import base64
import re
from typing import Callable, NamedTuple, Optional

NTFY_ENV = "IZMIR_NTFY"  # per profile .env: "true" turns the notifications on
NTFY_URL_ENV = "IZMIR_NTFY_URL"  # where Izmir posts, e.g. http://127.0.0.1:2586
NTFY_TOPIC_ENV = "IZMIR_NTFY_TOPIC"  # the topic Izmir posts to and phones subscribe to
NTFY_TOKEN_ENV = "IZMIR_NTFY_TOKEN"  # Izmir's ntfy account (write only): an access token, or user:password
NTFY_APP_URL_ENV = "IZMIR_NTFY_APP_URL"  # the same server as phones reach it, e.g. https://my-hermes.example.ts.net:8443
NTFY_APP_USER_ENV = "IZMIR_NTFY_APP_USER"  # the phones' ntfy account (read only): its user name
NTFY_APP_PASSWORD_ENV = "IZMIR_NTFY_APP_PASSWORD"  # the phones' ntfy account: its password
TITLE = "Purpie"  # notification title
TEXT = "You have messages in Purpie"  # notification text: always this, never anything from a chat
ICON = "https://raw.githubusercontent.com/serkanmulayim/purpie/main/shared/brand/logo.png"  # notification icon
DEFAULT_URL = "http://127.0.0.1:2586"  # an ntfy server on the Hermes machine
GRACE_S = 10.0  # a phone that asks for news within this time after a message shows it itself: no notification
TIMEOUT_S = 10.0  # one post to the ntfy server may take this long
URL_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:[0-9]{1,5})?$")  # scheme, host and port only: no path, no query
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # ntfy's own rule for topic names
PLAIN_RE = re.compile(r"^[\x21-\x7e]*$")  # visible ASCII without spaces: safe inside an HTTP header


class Ntfy(NamedTuple):
    """One profile's ntfy settings, checked."""

    url: str  # where Izmir posts
    topic: str  # the topic
    token: str  # Izmir's account ("" = the server asks for none)
    app_url: str  # the server's address for phones
    app_user: str  # the phones' user name ("" = none)
    app_password: str  # the phones' password


def read(secret: Callable[[str], Optional[str]]) -> tuple[Optional[Ntfy], list[str]]:
    """The settings as ``secret(name)`` returns them: (settings, []) when they are complete, else (None, problems)."""
    def value(name: str) -> str:
        """One setting, trimmed."""
        return (secret(name) or "").strip()

    url, app_url = value(NTFY_URL_ENV).rstrip("/"), value(NTFY_APP_URL_ENV).rstrip("/")
    topic, token = value(NTFY_TOPIC_ENV), value(NTFY_TOKEN_ENV)
    user, password = value(NTFY_APP_USER_ENV), value(NTFY_APP_PASSWORD_ENV)
    problems = []
    if not URL_RE.match(url):
        problems.append(f"{NTFY_URL_ENV} must be http(s)://host[:port]")
    if not URL_RE.match(app_url):
        problems.append(f"{NTFY_APP_URL_ENV} must be http(s)://host[:port]")
    if not TOPIC_RE.match(topic):
        problems.append(f"{NTFY_TOPIC_ENV} must be 1-64 letters, digits, - or _")
    if not all(PLAIN_RE.match(text) for text in (token, user, password)) or ":" in user:
        problems.append("the ntfy accounts must be visible ASCII without spaces (and no colon in the user name)")
    return (None, problems) if problems else (Ntfy(url, topic, token, app_url, user, password), [])


def enabled(secret: Callable[[str], Optional[str]]) -> bool:
    """Whether the profile has the notifications turned on (IZMIR_NTFY)."""
    return (secret(NTFY_ENV) or "").strip().lower() in ("1", "true", "yes")


def active(secret: Callable[[str], Optional[str]]) -> Optional[Ntfy]:
    """The settings when the notifications are on and complete, else None."""
    return read(secret)[0] if enabled(secret) else None


def headers(token: str) -> dict[str, str]:
    """The headers of every notification: the fixed title and icon, and Izmir's account."""
    out = {"Title": TITLE, "Icon": ICON, "Content-Type": "text/plain; charset=utf-8"}
    if ":" in token:  # user:password
        out["Authorization"] = "Basic " + base64.b64encode(token.encode()).decode()
    elif token:
        out["Authorization"] = "Bearer " + token
    return out


def app_details(ntfy: Ntfy) -> dict[str, str]:
    """What a paired phone needs to subscribe in its ntfy app (GET /v1/p/{profile}/notifications)."""
    return {"url": ntfy.app_url, "topic": ntfy.topic, "user": ntfy.app_user, "password": ntfy.app_password}


async def publish(ntfy: Ntfy) -> tuple[bool, str]:
    """Post the fixed notification to the topic: (True, "") or (False, why not). Never raises."""
    try:
        import aiohttp  # comes with Hermes's [messaging] extra, like Izmir's server
        timeout = aiohttp.ClientTimeout(total=TIMEOUT_S)
        async with aiohttp.ClientSession(timeout=timeout) as session:  # trust_env is off: no proxy from the environment
            async with session.post(f"{ntfy.url}/{ntfy.topic}", data=TEXT.encode(), headers=headers(ntfy.token),
                                    allow_redirects=False) as response:
                if response.status == 200:
                    return True, ""
                return False, f"the ntfy server answered {response.status}"
    except Exception as exc:  # unreachable, refused, timed out: chats are not affected
        return False, f"the ntfy server did not answer ({type(exc).__name__})"
