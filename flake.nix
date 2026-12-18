{
  description = "Ant Lab — Langton's Ant viewer (PyQt6 MVC app; source root: src/)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      # PyQt6 from nixpkgs does not build cleanly on macOS, so Linux only.
      supportedSystems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;

      # An unwrapped `python` importing PyQt6 does not know where Qt's platform
      # plugins (xcb, wayland, offscreen) live, so point it at the *same* qtbase
      # that python3Packages.pyqt6 was built against.
      qtEnv = pkgs: {
        QT_QPA_PLATFORM_PLUGIN_PATH = "${pkgs.qt6.qtbase}/plugins/platforms";
        QT_PLUGIN_PATH = "${pkgs.qt6.qtbase}/plugins";
      };

      pythonWithDeps = pkgs:
        pkgs.python3.withPackages (ps: with ps; [
          pyqt6
          pytest
          pytest-qt
          pytest-cov
          pytest-mock
        ]);
    in
    {
      # nix develop          -> interactive shell with everything installed
      #   antlab              runs the GUI        (python app.py in src/)
      #   antlab-test         runs pytest headless (QT_QPA_PLATFORM=offscreen)
      devShells = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
        in
        {
          default = pkgs.mkShell {
            packages = [
              (pythonWithDeps pkgs)
              pkgs.ruff
            ];

            inherit (qtEnv pkgs) QT_QPA_PLATFORM_PLUGIN_PATH QT_PLUGIN_PATH;

            shellHook = ''
              echo "Ant Lab dev shell (PyQt6)"
              echo "  run app   : antlab"
              echo "  run tests : antlab-test [-k expression]"
              echo "  lint      : ruff check src"
              antlab()      { (cd src && exec python app.py "$@"); }
              antlab-test() { (cd src && QT_QPA_PLATFORM=offscreen exec pytest "$@"); }
            '';
          };
        });

      # nix run .#            -> launch the GUI straight from the working tree
      # nix shell .#          -> put the `ant-lab` command on $PATH
      packages = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
          env = qtEnv pkgs;
        in
        {
          default = pkgs.writeShellScriptBin "ant-lab" ''
            export QT_QPA_PLATFORM_PLUGIN_PATH="${env.QT_QPA_PLATFORM_PLUGIN_PATH}"
            export QT_PLUGIN_PATH="${env.QT_PLUGIN_PATH}"
            # app.py's directory lands on sys.path[0], so the bare
            # `from model... import ...` imports resolve.
            exec "${pythonWithDeps pkgs}/bin/python" "${self}/src/app.py" "$@"
          '';

          # nix run .#diagrams   -> re-render docs/out/*.png from docs/diagrams/*.puml
          #
          # PlantUML needs a JRE, which the dev shell deliberately does not
          # carry, so this is its own package rather than a shell function.
          #
          # Note the absolute -o: PlantUML resolves a relative output directory
          # against each source file's own directory, so a bare `docs/out` here
          # would quietly write into docs/diagrams/docs/out. The check on
          # docs/diagrams keeps the same mistake from happening by running the
          # command from somewhere else.
          diagrams = pkgs.writeShellScriptBin "ant-lab-diagrams" ''
            if [ ! -d docs/diagrams ]; then
              echo "ant-lab-diagrams: run from the repo root (no docs/diagrams here)" >&2
              exit 1
            fi
            exec ${pkgs.plantuml}/bin/plantuml -tpng -o "$PWD/docs/out" docs/diagrams/*.puml
          '';
        });
    };
}
