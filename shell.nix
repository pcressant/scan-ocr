{ pkgs ? import <nixpkgs> { } }:

let
  python = pkgs.python3.withPackages (pythonPackages: [
    pythonPackages.pygobject3
  ]);
in
pkgs.mkShell {
  packages = [
    python
    pkgs.accerciser
    pkgs.at-spi2-core
    pkgs.gettext
    pkgs.glib
    pkgs.gobject-introspection
    pkgs.gtk4
    pkgs.libadwaita
    pkgs.orca
  ];
}
