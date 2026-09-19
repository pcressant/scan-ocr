{
  description = "Accessible GTK scanning and OCR application";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    orca-main = {
      url = "git+https://gitlab.gnome.org/GNOME/orca.git?ref=main";
      flake = false;
    };
    orca-overlays = {
      # /path/to/nixos is a symlink; path inputs require its real path.
      url = "path:/path/to/nixos/overlays";
      flake = false;
    };
  };

  outputs =
    inputs@{ nixpkgs, orca-overlays, ... }:
    let
      supportedSystems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;
      packagesFor =
        system:
        let
          basePkgs = import nixpkgs { inherit system; };
          orcaModule = import "${orca-overlays}/orca.nix" {
            inherit inputs;
            pkgs = basePkgs;
          };
          pkgs = import nixpkgs {
            inherit system;
            overlays = orcaModule.nixpkgs.overlays;
          };
          python = pkgs.python3.withPackages (pythonPackages: [
            pythonPackages.pygobject3
            # printing.py binds cairo through gi.require_foreign.
            pythonPackages.pycairo
          ]);
          # The shell also needs the standard packaging tools, which have no
          # place in the runtime closure of the application itself.
          devPython = pkgs.python3.withPackages (pythonPackages: [
            pythonPackages.pygobject3
            pythonPackages.pycairo
            pythonPackages.build
            pythonPackages.installer
            pythonPackages.setuptools
            pythonPackages.wheel
          ]);
          tesseract = pkgs.tesseract5.override {
            enableLanguages = [
              "eng"
              "fra"
              "osd"
            ];
          };
          runtimeTools = [
            pkgs.sane-backends
            tesseract
            pkgs.unpaper
            pkgs.poppler-utils
          ];
          translations =
            pkgs.runCommand "scanocr-translations"
              {
                nativeBuildInputs = [ pkgs.gettext ];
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
            pkgs.runCommand "scanocr-user-guides"
              {
                nativeBuildInputs = [ pkgs.pandoc ];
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
            pkgs.runCommand "scanocr-gsettings-schemas"
              {
                nativeBuildInputs = [ pkgs.glib ];
              }
              ''
                schemaDir="$out/share/glib-2.0/schemas"
                mkdir -p "$schemaDir"
                cp ${./scanocr/data/org.scanocr.ScanOCR.gschema.xml} "$schemaDir/"
                glib-compile-schemas --strict "$schemaDir"
              '';
          scanocr = pkgs.stdenvNoCC.mkDerivation {
            pname = "scanocr";
            # Single source of truth, shared with pyproject.toml and the PKGBUILD.
            version =
              let
                lines = pkgs.lib.splitString "\n" (builtins.readFile ./scanocr/__init__.py);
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
              pkgs.desktop-file-utils
              pkgs.glib
              # Puts the typelibs of buildInputs on GI_TYPELIB_PATH for checkPhase.
              pkgs.gobject-introspection
              pkgs.makeWrapper
              pkgs.wrapGAppsHook4
              pkgs.xvfb-run
            ];
            buildInputs = [
              pkgs.at-spi2-core
              pkgs.gtk4
              pkgs.libadwaita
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
              cp scanocr/data/org.scanocr.ScanOCR.gschema.xml "$testSchemaDir/"
              glib-compile-schemas --strict "$testSchemaDir"
              GSETTINGS_SCHEMA_DIR="$testSchemaDir" PYTHONPATH="$PWD" \
                xvfb-run -a ${python}/bin/python3 -m unittest -v
              glib-compile-schemas --strict --dry-run scanocr/data
              desktop-file-validate scanocr/data/org.scanocr.ScanOCR.desktop
            '';

            installPhase = ''
              runHook preInstall
              mkdir -p "$out/bin" "$out/lib"
              cp -r scanocr "$out/lib/scanocr"
              # The test phase leaves byte-code caches beside the sources.
              find "$out/lib/scanocr" -type d -name __pycache__ -prune -exec rm -rf -- {} +
              install -Dm644 scanocr/data/org.scanocr.ScanOCR.desktop \
                "$out/share/applications/org.scanocr.ScanOCR.desktop"
              makeWrapper ${python}/bin/python3 "$out/bin/scanocr" \
                --add-flags "-m scanocr" \
                --prefix PYTHONPATH : "$out/lib" \
                --prefix PATH : "${pkgs.lib.makeBinPath runtimeTools}" \
                --set SCANOCR_LOCALE_DIR "${translations}/share/locale" \
                --set SCANOCR_DOC_DIR "${userGuides}/share/doc/scanocr" \
                --set GSETTINGS_SCHEMA_DIR "${schemas}/share/glib-2.0/schemas"
              runHook postInstall
            '';
          };
        in
        {
          inherit
            devPython
            pkgs
            python
            runtimeTools
            scanocr
            schemas
            tesseract
            translations
            userGuides
            ;
        };
    in
    {
      packages = forAllSystems (
        system:
        let
          local = packagesFor system;
        in
        {
          inherit (local) scanocr;
          default = local.scanocr;
        }
      );

      apps = forAllSystems (
        system:
        let
          local = packagesFor system;
        in
        {
          scanocr = {
            type = "app";
            program = "${local.scanocr}/bin/scanocr";
          };
          default = {
            type = "app";
            program = "${local.scanocr}/bin/scanocr";
          };
        }
      );

      devShells = forAllSystems (
        system:
        let
          local = packagesFor system;
          inherit (local) pkgs devPython;
        in
        {
          default = pkgs.mkShell {
            packages = [
              devPython
              pkgs.accerciser
              pkgs.desktop-file-utils
              pkgs.at-spi2-core
              pkgs.gettext
              pkgs.glib
              pkgs.gobject-introspection
              pkgs.gtk4
              pkgs.libadwaita
              pkgs.orca
              pkgs.pandoc
              pkgs.sane-backends
              local.tesseract
              pkgs.unpaper
              pkgs.poppler-utils
              pkgs.xvfb-run
            ];
            shellHook = ''
              export SCANOCR_LOCALE_DIR="${local.translations}/share/locale"
              export SCANOCR_DOC_DIR="${local.userGuides}/share/doc/scanocr"
              export GSETTINGS_SCHEMA_DIR="${local.schemas}/share/glib-2.0/schemas"
            '';
          };
        }
      );
    };
}
