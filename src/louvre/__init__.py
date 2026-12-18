"""louvre."""

from importlib import metadata
from typing import Final

#: louvre's name on PyPI, where `louvre` is another project's. The `louvre` command and package keep theirs.
DISTRIBUTION: Final = "eddieland-louvre"


def version() -> str:
    """Return the installed louvre's version.

    Returns:
        The version its metadata records, which the latest `v*` tag set at build time (D004).
    """
    return metadata.version(DISTRIBUTION)
