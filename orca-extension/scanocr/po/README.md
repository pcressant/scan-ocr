# Extension translations

The Orca extension is a package extension, so its gettext domain is the package
directory name: `scanocr`. Extract its strings from the repository root with:

```sh
xgettext --language=Python --from-code=UTF-8 \
  --keyword=_ --files-from=orca-extension/scanocr/po/POTFILES.in \
  --output=orca-extension/scanocr/po/scanocr.pot
```

Compiled catalogs belong in
`orca-extension/scanocr/locale/<language>/LC_MESSAGES/scanocr.mo`. The French
catalog is included in compiled form because the extension is installed by
copying its directory directly into Orca's user-extension directory.
