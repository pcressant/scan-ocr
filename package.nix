# The ScanOCR application, as a plain nixpkgs derivation. It is buildable with
# `callPackage` from any nixpkgs checkout and needs none of the overlays the
# development shell uses for Orca.
{
  lib,
  stdenvNoCC,
  appstream,
  runCommand,
  at-spi2-core,
  desktop-file-utils,
  gettext,
  glib,
  gobject-introspection,
  gtk4,
  libadwaita,
  makeWrapper,
  pandoc,
  poppler-utils,
  python3,
  sane-backends,
  tesseract5,
  unpaper,
  wrapGAppsHook4,
  xvfb-run,
}:

let
  python = python3.withPackages (pythonPackages: [
    pythonPackages.pygobject3
    # printing.py binds cairo through gi.require_foreign.
    pythonPackages.pycairo
  ]);
  tesseract = tesseract5.override {
    enableLanguages = [
      "eng"
      "fra"
      "osd"
    ];
  };
  runtimeTools = [
    sane-backends
    tesseract
    unpaper
    poppler-utils
  ];
  translations =
    runCommand "scanocr-translations"
      {
        nativeBuildInputs = [ gettext ];
      }
      ''
        for poFile in ${./po}/*.po; do
          language="$(basename "$poFile" .po)"
          destination="$out/share/locale/$language/LC_MESSAGES"
          mkdir -p "$destination"
          msgfmt --check --output-file "$destination/scanocr.mo" "$poFile"
        done
      '';
  userGuides =
    runCommand "scanocr-user-guides"
      {
        nativeBuildInputs = [ pandoc ];
      }
      ''
        destination="$out/share/doc/scanocr"
        mkdir -p "$destination"
        build_guide() {
          pandoc --standalone --from gfm --to html5 \
            --metadata lang="$1" --metadata pagetitle="$2" \
            "${./docs}/user-guide.$1.md" \
            | sed 's/user-guide\.\(en\|fr\)\.md/user-guide.\1.html/g' \
            > "$destination/user-guide.$1.html"
        }
        build_guide en "ScanOCR User Guide"
        build_guide fr "Guide d'utilisation de ScanOCR"
      '';
  schemas =
    runCommand "scanocr-gsettings-schemas"
      {
        nativeBuildInputs = [ glib ];
      }
      ''
        schemaDir="$out/share/glib-2.0/schemas"
        mkdir -p "$schemaDir"
        cp ${./scanocr/data/io.github.pcressant.ScanOCR.gschema.xml} "$schemaDir/"
        glib-compile-schemas --strict "$schemaDir"
      '';
in
stdenvNoCC.mkDerivation {
  pname = "scanocr";
  # Single source of truth, shared with pyproject.toml and the PKGBUILD.
  version =
    let
      lines = lib.splitString "\n" (builtins.readFile ./scanocr/__init__.py);
      matches = builtins.filter (match: match != null) (
        map (line: builtins.match ''__version__ = "([^"]+)"'' line) lines
      );
    in
    if matches == [ ] then
      throw "scanocr/__init__.py does not define __version__"
    else
      builtins.head (builtins.head matches);
  src = ./.;

  nativeBuildInputs = [
    appstream
    desktop-file-utils
    glib
    # Puts the typelibs of buildInputs on GI_TYPELIB_PATH for checkPhase.
    gobject-introspection
    makeWrapper
    wrapGAppsHook4
    xvfb-run
  ];
  buildInputs = [
    at-spi2-core
    gtk4
    libadwaita
  ];

  doCheck = true;
  checkPhase = ''
    # The interface tests need writable session directories, and must
    # never reach dconf or the accessibility bus, which the sandbox lacks.
    export HOME="$TMPDIR/home"
    export XDG_CACHE_HOME="$TMPDIR/cache"
    export XDG_CONFIG_HOME="$TMPDIR/config"
    export XDG_RUNTIME_DIR="$TMPDIR/runtime"
    mkdir -p "$HOME" "$XDG_CACHE_HOME" "$XDG_CONFIG_HOME" "$XDG_RUNTIME_DIR"
    export GSETTINGS_BACKEND=memory
    export NO_AT_BRIDGE=1

    testSchemaDir="$TMPDIR/scanocr-schemas"
    mkdir -p "$testSchemaDir"
    cp scanocr/data/io.github.pcressant.ScanOCR.gschema.xml "$testSchemaDir/"
    glib-compile-schemas --strict "$testSchemaDir"
    GSETTINGS_SCHEMA_DIR="$testSchemaDir" PYTHONPATH="$PWD" \
      xvfb-run -a ${python}/bin/python3 -m unittest -v
    glib-compile-schemas --strict --dry-run scanocr/data
    desktop-file-validate scanocr/data/io.github.pcressant.ScanOCR.desktop
    appstreamcli validate --no-net scanocr/data/io.github.pcressant.ScanOCR.metainfo.xml
  '';

  installPhase = ''
    runHook preInstall
    mkdir -p "$out/bin" "$out/lib"
    cp -r scanocr "$out/lib/scanocr"
    # The test phase leaves byte-code caches beside the sources.
    find "$out/lib/scanocr" -type d -name __pycache__ -prune -exec rm -rf -- {} +
    install -Dm644 scanocr/data/io.github.pcressant.ScanOCR.desktop \
      "$out/share/applications/io.github.pcressant.ScanOCR.desktop"
    install -Dm644 scanocr/data/icons/io.github.pcressant.ScanOCR.svg \
      -t "$out/share/icons/hicolor/scalable/apps"
    install -Dm644 scanocr/data/icons/io.github.pcressant.ScanOCR-symbolic.svg \
      -t "$out/share/icons/hicolor/symbolic/apps"
    install -Dm644 scanocr/data/io.github.pcressant.ScanOCR.metainfo.xml \
      -t "$out/share/metainfo"
    # The optional Orca extension, with the helper that approves it per user.
    # The helper finds the extension under the share directory of its prefix.
    install -Dm644 orca-extension/scanocr/__init__.py \
      -t "$out/share/scanocr/orca-extension/scanocr"
    for catalog in orca-extension/scanocr/locale/*/LC_MESSAGES/scanocr.mo; do
      install -Dm644 "$catalog" \
        "$out/share/scanocr/orca-extension/scanocr/''${catalog#orca-extension/scanocr/}"
    done
    install -Dm755 scripts/install-orca-extension.sh \
      "$out/bin/scanocr-install-orca-extension"
    makeWrapper ${python}/bin/python3 "$out/bin/scanocr" \
      --add-flags "-m scanocr" \
      --prefix PYTHONPATH : "$out/lib" \
      --prefix PATH : "${lib.makeBinPath runtimeTools}" \
      --set SCANOCR_LOCALE_DIR "${translations}/share/locale" \
      --set SCANOCR_DOC_DIR "${userGuides}/share/doc/scanocr" \
      --set GSETTINGS_SCHEMA_DIR "${schemas}/share/glib-2.0/schemas"
    runHook postInstall
  '';

  # The development shell reuses these without rebuilding them.
  passthru = {
    inherit
      python
      runtimeTools
      schemas
      tesseract
      translations
      userGuides
      ;
  };

  meta = {
    description = "Accessible GTK4 scanning and OCR application read with a screen reader";
    license = lib.licenses.gpl3Plus;
    mainProgram = "scanocr";
    platforms = lib.platforms.linux;
  };
}
