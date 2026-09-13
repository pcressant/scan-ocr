# Translations

ScanOCR uses the stable gettext domain `scanocr`. Source strings are written in
English, `fr.po` contains the French translation, and strings are extracted
from the files listed in `POTFILES.in`.

To refresh the template from the repository root:

```sh
xgettext --language=Python --from-code=UTF-8 \
  --keyword=_ --keyword=ngettext:1,2 \
  --files-from=po/POTFILES.in --output=po/scanocr.pot
```

The Nix environments compile application catalogs automatically. Outside Nix,
compiled catalogs belong in `locale/<language>/LC_MESSAGES/scanocr.mo`.
