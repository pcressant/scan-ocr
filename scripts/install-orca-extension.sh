#!/usr/bin/env bash

set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_dir="$(cd -- "$script_dir/.." && pwd)"
data_dir="${XDG_DATA_HOME:-${HOME}/.local/share}"
extension_parent="$data_dir/orca/extensions"
destination="$extension_parent/scanocr"

# A checkout keeps the extension beside this script; an installed copy keeps it
# under the share directory of the same prefix, so no absolute path is assumed.
source_dir=""
for candidate in \
    "${SCANOCR_ORCA_EXTENSION_DIR:-}" \
    "$project_dir/orca-extension/scanocr" \
    "$project_dir/share/scanocr/orca-extension/scanocr"
do
    if [[ -n "$candidate" && -f "$candidate/__init__.py" ]]; then
        source_dir="$candidate"
        break
    fi
done

if [[ -z "$source_dir" ]]; then
    echo "ScanOCR Orca extension not found" >&2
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
