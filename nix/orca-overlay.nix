{ orca-main }:
final: prev: {
  orca =
    let
      # Keep the Python interpreter, PyGObject, the Atspi typelib and its
      # Python override in the same final package set.
      baseOrca = prev.orca.override {
        python3 = final.python3;
        at-spi2-atk = final.at-spi2-atk;
        at-spi2-core = final.at-spi2-core;
        gobject-introspection = final.gobject-introspection;
        procps = final.procps;
        xkbcomp = final.xkbcomp;
      };
      python = final.python3;
      atspi = final.at-spi2-core;
      atspiPythonPath = "${atspi}/lib/python${python.pythonVersion}/site-packages";
      atspiTypelibPath = "${atspi}/lib/girepository-1.0";
      introspectionTypelibPath = "${final.gobject-introspection}/lib/girepository-1.0";
    in
    baseOrca.overrideAttrs (old: {
      version = "main-${orca-main.shortRev or "unknown"}";
      src = orca-main;
      patches = [ ];

      postPatch = (old.postPatch or "") + ''
        substituteInPlace src/orca/orca_bin.py.in \
          --replace-fail '"pgrep"' '"${final.procps}/bin/pgrep"'

        substituteInPlace src/orca/orca_modifier_manager.py \
          --replace-fail '"xkbcomp"' '"${final.xkbcomp}/bin/xkbcomp"'
      '';

      cargoRoot = "subprojects/mathcat-py";
      cargoDeps = final.rustPlatform.importCargoLock {
        lockFile = "${orca-main}/subprojects/mathcat-py/Cargo.lock";
      };

      nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [
        final.cargo
        final.rustc
        final.rustPlatform.cargoSetupHook
      ];

      pythonPath = (old.pythonPath or [ ]) ++ [
        atspi
        final.python3Packages.babel
      ];

      # wrapGAppsHook creates the outer C wrapper before wrapPythonPrograms
      # injects Python paths into bin/.orca-wrapped. Also expose the Atspi
      # override through the outer wrapper so the live process environment is
      # explicit and inspectable through /proc/$pid/environ.
      preFixup = (old.preFixup or "") + ''
        makeWrapperArgs+=(--prefix PYTHONPATH : ${atspiPythonPath})
      '';

      postFixup = (old.postFixup or "") + ''
          test -f ${atspiPythonPath}/gi/overrides/Atspi.py
          test -f ${atspiTypelibPath}/Atspi-2.0.typelib

          grep -aF ${atspiPythonPath} $out/bin/orca >/dev/null
          grep -F ${atspiPythonPath} $out/bin/.orca-wrapped >/dev/null

          env -i \
            PYTHONNOUSERSITE=true \
          PYTHONPATH=${atspiPythonPath}:${
            python.pkgs.makePythonPath (
              (old.pythonPath or [ ])
              ++ [
                atspi
                final.python3Packages.babel
              ]
            )
          } \
            GI_TYPELIB_PATH=${atspiTypelibPath}:${introspectionTypelibPath} \
          ${python.interpreter} -c '
        import gi
        gi.require_version("Atspi", "2.0")
        import gi.overrides.Atspi as override
        expected = "${atspiPythonPath}/gi/overrides/Atspi.py"
        actual = override.__file__
        assert actual == expected, f"unexpected Atspi override: {actual!r}, expected {expected!r}"
        from gi.repository import Atspi
        assert Atspi.Accessible.__module__ == "gi.overrides.Atspi", Atspi.Accessible.__module__
        assert Atspi.get_version()[0] == 2, Atspi.get_version()
        print(actual)
          '
      '';
    });
}
