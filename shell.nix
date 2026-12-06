{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  packages = [
    (pkgs.python3.withPackages (p: [ p.pyside6 p.ebooklib p.beautifulsoup4 p.pytest ]))
  ];
}
