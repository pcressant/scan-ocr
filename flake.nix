{
  description = "ScanOCR phase-one GTK and Orca accessibility prototype";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { nixpkgs, ... }:
    let
      supportedSystems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;
      packagesFor = system:
        let
          pkgs = import nixpkgs { inherit system; };
          python = pkgs.python3.withPackages (pythonPackages: [
            pythonPackages.pygobject3
          ]);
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
                --prefix PYTHONPATH : "$out/lib"
              runHook postInstall
            '';
          };
        in
        { inherit pkgs python scanocr; };
    in
    {
      packages = forAllSystems (system:
        let local = packagesFor system;
        in {
          inherit (local) scanocr;
          default = local.scanocr;
        });

      apps = forAllSystems (system:
        let local = packagesFor system;
        in {
          scanocr = {
            type = "app";
            program = "${local.scanocr}/bin/scanocr";
          };
          default = {
            type = "app";
            program = "${local.scanocr}/bin/scanocr";
          };
        });

      devShells = forAllSystems (system:
        let
          local = packagesFor system;
          inherit (local) pkgs python;
        in {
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
          };
        });
    };
}
