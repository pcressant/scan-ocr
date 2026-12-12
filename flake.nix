{
  description = "Accessible GTK scanning and OCR application";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    orca-main = {
      url = "git+https://gitlab.gnome.org/GNOME/orca.git?ref=main";
      flake = false;
    };
  };

  outputs =
    inputs@{ nixpkgs, ... }:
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
          orcaOverlay = import ./nix/orca-overlay.nix {
            inherit (inputs) orca-main;
          };
          # Only the development shell needs the Orca overlay; the application
          # itself is built from plain nixpkgs.
          pkgs = import nixpkgs {
            inherit system;
            overlays = [ orcaOverlay ];
          };
          scanocr = basePkgs.callPackage ./package.nix { };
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
        in
        {
          inherit
            devPython
            pkgs
            scanocr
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

      # The package's check phase runs the whole test suite under Xvfb.
      checks = forAllSystems (system: {
        scanocr = (packagesFor system).scanocr;
      });

      apps = forAllSystems (
        system:
        let
          local = packagesFor system;
        in
        {
          scanocr = {
            type = "app";
            program = "${local.scanocr}/bin/scanocr";
            inherit (local.scanocr) meta;
          };
          default = {
            type = "app";
            program = "${local.scanocr}/bin/scanocr";
            inherit (local.scanocr) meta;
          };
        }
      );

      devShells = forAllSystems (
        system:
        let
          local = packagesFor system;
          inherit (local) pkgs devPython scanocr;
        in
        {
          default = pkgs.mkShell {
            packages = [
              devPython
              pkgs.accerciser
              pkgs.appstream
              pkgs.dbus
              pkgs.desktop-file-utils
              pkgs.at-spi2-core
              pkgs.gettext
              pkgs.glib
              pkgs.imagemagick
              pkgs.gobject-introspection
              pkgs.gtk4
              pkgs.libadwaita
              pkgs.orca
              pkgs.pandoc
              pkgs.sane-backends
              scanocr.tesseract
              pkgs.unpaper
              pkgs.poppler-utils
              pkgs.xvfb-run
            ];
            shellHook = ''
              export SCANOCR_LOCALE_DIR="${scanocr.translations}/share/locale"
              export SCANOCR_DOC_DIR="${scanocr.userGuides}/share/doc/scanocr"
              export GSETTINGS_SCHEMA_DIR="${scanocr.schemas}/share/glib-2.0/schemas"
            '';
          };
        }
      );
    };
}
