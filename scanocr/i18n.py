"""gettext setup shared by the application UI."""

from __future__ import annotations

import gettext
from pathlib import Path

GETTEXT_DOMAIN = "scanocr"
LOCALE_DIR = Path(__file__).resolve().parent.parent / "locale"

gettext.bindtextdomain(GETTEXT_DOMAIN, LOCALE_DIR)
gettext.textdomain(GETTEXT_DOMAIN)

_ = gettext.gettext
ngettext = gettext.ngettext
