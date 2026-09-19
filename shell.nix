{
  pkgs ? import <nixpkgs> { },
}:

let
  lock = builtins.fromJSON (builtins.readFile ./flake.lock);
  orcaLocked = lock.nodes."orca-main".locked;
  orcaMain = builtins.fetchGit {
    inherit (orcaLocked) ref rev url;
  };
  orcaModule = import /path/to/nixos/overlays/orca.nix {
    inputs.orca-main = orcaMain;
    inherit pkgs;
  };
  projectPkgs = import pkgs.path {
    system = pkgs.stdenv.hostPlatform.system;
    overlays = orcaModule.nixpkgs.overlays;
  };
  python = projectPkgs.python3.withPackages (pythonPackages: [
    pythonPackages.pygobject3
    # printing.py binds cairo through gi.require_foreign.
    pythonPackages.pycairo
    # The standard packaging tools, used to build and install the wheel.
    pythonPackages.build
    pythonPackages.installer
    pythonPackages.setuptools
    pythonPackages.wheel
  ]);
  tesseract = projectPkgs.tesseract5.override {
    enableLanguages = [
      "eng"
      "fra"
      "osd"
    ];
  };
  translations =
    projectPkgs.runCommand "scanocr-translations"
      {
        nativeBuildInputs = [ projectPkgs.gettext ];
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
    projectPkgs.runCommand "scanocr-user-guides"
      {
        nativeBuildInputs = [ projectPkgs.pandoc ];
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
    projectPkgs.runCommand "scanocr-gsettings-schemas"
      {
        nativeBuildInputs = [ projectPkgs.glib ];
      }
      ''
        schemaDir="$out/share/glib-2.0/schemas"
        mkdir -p "$schemaDir"
        cp ${./scanocr/data/org.scanocr.ScanOCR.gschema.xml} "$schemaDir/"
        glib-compile-schemas --strict "$schemaDir"
      '';
in
projectPkgs.mkShell {
  packages = [
    python
    projectPkgs.accerciser
    projectPkgs.at-spi2-core
    projectPkgs.desktop-file-utils
    projectPkgs.gettext
    projectPkgs.glib
    projectPkgs.gobject-introspection
    projectPkgs.gtk4
    projectPkgs.libadwaita
    projectPkgs.orca
    projectPkgs.pandoc
    projectPkgs.sane-backends
    tesseract
    projectPkgs.unpaper
    projectPkgs.poppler-utils
    projectPkgs.xvfb-run
  ];
  shellHook = ''
    export SCANOCR_LOCALE_DIR="${translations}/share/locale"
    export SCANOCR_DOC_DIR="${userGuides}/share/doc/scanocr"
    export GSETTINGS_SCHEMA_DIR="${schemas}/share/glib-2.0/schemas"
  '';
}
