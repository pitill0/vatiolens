#!/bin/bash
set -euo pipefail
ROOT=$(git rev-parse --show-toplevel)
DEST=${1:?Specify a new absolute destination directory}
[[ $DEST = /* && ! -e $DEST ]]
[[ -z $(git -C "$ROOT" status --porcelain) ]]
TREE=$(git -C "$ROOT" rev-parse HEAD^{tree})
VERSION=0.0.0.tree${TREE:0:12}
WORK=$(mktemp -d)
echo "SOURCE_WORK=$WORK"
mkdir -p "$WORK/vatiolens-$VERSION" "$DEST"
git -C "$ROOT" archive HEAD | tar -xf - -C "$WORK/vatiolens-$VERSION"
(cd "$WORK/vatiolens-$VERSION"; GOTOOLCHAIN=local go mod vendor)
ARCHIVE="vatiolens-$VERSION.tar.gz"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$WORK" -cf - "vatiolens-$VERSION" | gzip -n > "$DEST/$ARCHIVE"
for pair in 'vatiolens-grid:crux' 'vatiolens-inverter:crux-inverter' 'vatiolens-inverter-oci:crux-inverter-oci'; do
    name=${pair%%:*}; dir=${pair#*:}
    mkdir "$DEST/$name"
    sed "s/treeSNAPSHOT/tree${TREE:0:12}/g" "$ROOT/deploy/$dir/Pkgfile" > "$DEST/$name/Pkgfile"
    cp "$DEST/$ARCHIVE" "$DEST/$name/$ARCHIVE"
done
sha256sum "$DEST/$ARCHIVE"
echo "TREE=$TREE VERSION=$VERSION PORTS=$DEST"
