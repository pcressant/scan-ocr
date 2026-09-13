#!/usr/bin/env bash

set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_dir="$(cd -- "$script_dir/.." && pwd)"
source_dir="$project_dir/orca-extension/scanocr"
data_dir="${XDG_DATA_HOME:-${HOME}/.local/share}"
extension_parent="$data_dir/orca/extensions"
destination="$extension_parent/scanocr"

if [[ ! -f "$source_dir/__init__.py" ]]; then
    echo "ScanOCR Orca extension not found: $source_dir" >&2
    exit 1
fi

case "$destination" in
    */orca/extensions/scanocr) ;;
    *)
        echo "Refusing unexpected extension destination: $destination" >&2
        exit 1
        ;;
esac

install -d -- "$extension_parent"
rm -rf -- "$destination"
install -d -- "$destination"
cp -a -- "$source_dir/." "$destination/"
find "$destination" -type d -name __pycache__ -prune -exec rm -rf -- {} +
find "$destination" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete

orca --approve-extension scanocr

echo "ScanOCR Orca extension installed and approved in: $destination"
echo "Reload Orca with: orca --replace"
