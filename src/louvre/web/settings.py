"""What a deployment is configured with, read from its environment once, when the app is built (docs/DEPLOY.md).

Nothing here is a secret kept in code: the GitHub app's secret is read from the environment, and only its presence is
ever shown.
"""

import os
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import Final, Self

from louvre.core import db
from louvre.core.accounts import Account
from louvre.core.maps import streets
from louvre.web.site import Site

#: Where Louvre's source is, which the pages that list things link to unless the deployment turns the link off.
SOURCE: Final = "https://github.com/eddieland/louvre"
#: How many pages may wait at once, where the server runs on: each holds a socket and little else.
MOST_WATCHES: Final = 200


@dataclass(frozen=True)
class Settings:
    """A deployment's configuration."""

    #: The Postgres database, or None when none is configured: the app then serves its pages and says so.
    database_url: str | None
    #: Where Louvre's pages are, such as `https://louvre.example.com`, for the links a publish returns; empty to use
    #: the address each request came to.
    base_url: str
    #: The GitHub OAuth app people sign in with; both empty when GitHub sign-in is off.
    github_client_id: str
    github_client_secret: str
    #: The GitHub logins allowed to sign in, lowercase; `*` in it lets anyone with a GitHub account in.
    allowed_logins: AbstractSet[str]
    #: Whether anyone may sign in as anyone by typing a name: for a local run, tests, and a throwaway preview only.
    dev_sign_in: bool
    #: Whether the demo's artifacts are published, and readable without signing in.
    demo: bool
    #: Whether the session cookie is sent over HTTPS only.
    secure_cookies: bool
    #: The TileJSON of the street tiles Louvre passes on to a map (louvre.core.maps.streets); empty for none.
    streets: str = streets.OPENFREEMAP
    #: How many open pages may wait at once to hear of a change to their artifact or board (louvre.web.api.watch); the
    #: rest, and every one when it is 0, learn of it when they next poll.
    watches: int = MOST_WATCHES
    #: The one person a personal instance is for (louvre.personal), or None: every request to it at this machine's own
    #: address is theirs, with no sign-in.
    owner: Account | None = None
    #: The other addresses a personal instance answers at, such as a tailnet's, by the name a request gives them: there
    #: a browser is its owner's once paired, and an agent by its token.
    listen: AbstractSet[str] = frozenset[str]()
    #: What the deployment's owner says on its pages: its name, a banner, a footer, and notes (louvre.web.site).
    site: Site = field(default_factory=Site)
    #: Whether the pages that list things link to Louvre's source on GitHub, at their foot.
    source_link: bool = True
    #: Whether Louvre's About page is served, and linked at the foot of the pages that list things.
    about_page: bool = True

    @classmethod
    def from_environ(cls, environ: Mapping[str, str] | None = None) -> Self:
        """Read the configuration from `environ`, this process's environment unless given.

        Returns:
            The settings.
        """
        env = os.environ if environ is None else environ
        allowed = {login.strip().lower() for login in env.get("LOUVRE_ALLOWED_LOGINS", "").split(",")}
        return cls(
            database_url=db.url_from(env),
            base_url=env.get("LOUVRE_BASE_URL", "").rstrip("/"),
            github_client_id=env.get("LOUVRE_GITHUB_CLIENT_ID", ""),
            github_client_secret=env.get("LOUVRE_GITHUB_CLIENT_SECRET", ""),
            allowed_logins=frozenset(allowed - {""}),
            dev_sign_in=_flag(env, "LOUVRE_DEV_SIGN_IN"),
            demo=_flag(env, "LOUVRE_DEMO"),
            # Vercel serves only HTTPS; a local run is plain HTTP.
            secure_cookies=bool(env.get("VERCEL")) or _flag(env, "LOUVRE_SECURE_COOKIES"),
            streets=env.get("LOUVRE_STREETS", streets.OPENFREEMAP).strip(),
            # On Vercel a page waiting would hold a function open, and most writes would come through another.
            watches=0 if env.get("VERCEL") else MOST_WATCHES,
            owner=_owner(env),
            listen=frozenset(a.strip().lower() for a in env.get("LOUVRE_LISTEN", "").split(",") if a.strip()),
            site=Site.from_environ(env),
            source_link=_flag(env, "LOUVRE_SOURCE_LINK", default=True),
            about_page=_flag(env, "LOUVRE_ABOUT_PAGE", default=True),
        )

    @property
    def source(self) -> str:
        """Where the pages link to Louvre's source; empty when the link is off."""
        return SOURCE if self.source_link else ""

    @property
    def github(self) -> bool:
        """Whether people can sign in with GitHub."""
        return bool(self.github_client_id and self.github_client_secret)

    def allows(self, login: str) -> bool:
        """Say whether the GitHub login `login` may sign in.

        Returns:
            True when it is on the allowlist, or the allowlist lets anyone in.
        """
        return "*" in self.allowed_logins or login.lower() in self.allowed_logins


def _owner(env: Mapping[str, str]) -> Account | None:
    login = env.get("LOUVRE_OWNER", "").strip().lower()
    if not login:
        return None
    return Account(f"local:{login}", login, env.get("LOUVRE_OWNER_NAME", "").strip() or login.title())


def _flag(env: Mapping[str, str], name: str, *, default: bool = False) -> bool:
    """Read the switch `name`: on for `1`, `true`, `yes`, or `on`, off for anything else, and `default` when unset."""
    value = env.get(name, "").strip().lower()
    return default if not value else value in {"1", "true", "yes", "on"}
