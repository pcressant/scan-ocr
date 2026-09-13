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
    projectPkgs.gettext
    projectPkgs.glib
    projectPkgs.gobject-introspection
    projectPkgs.gtk4
    projectPkgs.libadwaita
    projectPkgs.orca
    projectPkgs.sane-backends
    tesseract
    projectPkgs.unpaper
  ];
  shellHook = ''
    export SCANOCR_LOCALE_DIR="${translations}/share/locale"
    export GSETTINGS_SCHEMA_DIR="${schemas}/share/glib-2.0/schemas"
  '';
}
