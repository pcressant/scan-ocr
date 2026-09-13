{
  description = "ScanOCR phase-one GTK and Orca accessibility prototype";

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
          ]);
          translations = pkgs.runCommand "scanocr-translations" {
            nativeBuildInputs = [ pkgs.gettext ];
          } ''
            for poFile in ${./po}/*.po; do
              language="$(basename "$poFile" .po)"
              destination="$out/share/locale/$language/LC_MESSAGES"
              mkdir -p "$destination"
              msgfmt --check --output-file "$destination/scanocr.mo" "$poFile"
            done
          '';
          scanocr = pkgs.stdenvNoCC.mkDerivation {
            pname = "scanocr";
            version = "0.1.0";
            src = ./.;

            nativeBuildInputs = [
              pkgs.makeWrapper
              pkgs.wrapGAppsHook4
            ];
            buildInputs = [
              pkgs.at-spi2-core
              pkgs.gtk4
              pkgs.libadwaita
            ];

            installPhase = ''
              runHook preInstall
              mkdir -p "$out/bin" "$out/lib"
              cp -r scanocr "$out/lib/scanocr"
              makeWrapper ${python}/bin/python3 "$out/bin/scanocr" \
                --add-flags "-m scanocr" \
                --prefix PYTHONPATH : "$out/lib" \
                --set SCANOCR_LOCALE_DIR "${translations}/share/locale"
              runHook postInstall
            '';
          };
        in
        {
          inherit pkgs python scanocr translations;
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
          inherit (local) pkgs python;
        in
        {
          default = pkgs.mkShell {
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
            shellHook = ''
              export SCANOCR_LOCALE_DIR="${local.translations}/share/locale"
            '';
          };
        }
      );
    };
}
