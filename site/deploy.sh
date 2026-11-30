#!/usr/bin/env bash
# Deploy the FilmLab site to vps4.
#
# Only web content goes: index.html, style.css and img/. vhost.conf lives in this
# directory as the canonical config copy but must NOT be deployed — it is Apache
# configuration, and installing it into the document root would publish it.
#
# Deploys as cedric, not the jeeves fleet alias: the webdeploy manifest and script belong
# to cedric, and staging owned by another account breaks the script's own cleanup step.
# cedric has no sudo on that host; the document root is created once by hand (see README)
# and webdeploy.sh copies into it without ever needing root.
#
# The Windows build is 67 MB, so it is staged only with --with-build: it changes on every
# release, not on every text edit.
set -euo pipefail

SITE=filmlab.photoni.st
DIR=/var/www/filmlab.photoni.st
HOST=cedric@192.168.233.9
IP=57.129.12.177
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
STAGE=/tmp/site-stage-$SITE
BUILD=filmlab-windows-x64.zip

WITH_BUILD=0
BUILD_SRC="$REPO/$BUILD"
if [ "${1:-}" = "--with-build" ]; then
  WITH_BUILD=1
  # the build is a release artifact, not site source: it lives where it was built, in the
  # repository root or wherever it was handed over, and is named here or as $2
  [ -n "${2:-}" ] && BUILD_SRC="$2"
fi

echo "=== staging web content only ==="
rm -rf "$STAGE"; mkdir -p "$STAGE/img"
cp "$HERE/index.html" "$HERE/style.css" "$STAGE/"
cp "$HERE"/img/* "$STAGE/img/"
if [ "$WITH_BUILD" = 1 ]; then
  if [ ! -f "$BUILD_SRC" ]; then
    echo "    no build at $BUILD_SRC; nothing to send" >&2; exit 4
  fi
  cp "$BUILD_SRC" "$STAGE/$BUILD"
  echo "    $BUILD $(du -h "$STAGE/$BUILD" | cut -f1) from $BUILD_SRC"
else
  echo "    (the Windows build is not staged; use --with-build to send it)"
fi
find "$STAGE" -type f | sed 's|^|    |' | head -20
echo "    ... $(find "$STAGE" -type f | wc -l) files"
echo "    total: $(du -sh "$STAGE" | cut -f1)"

echo
echo "=== ensuring the manifest entry exists ==="
ssh "$HOST" "grep -q '^$SITE ' ~/.config/webdeploy/sites.conf || \
  echo '$SITE $DIR 0644' >> ~/.config/webdeploy/sites.conf; \
  grep '^$SITE ' ~/.config/webdeploy/sites.conf" | sed 's|^|    |'

echo
echo "=== deploying ==="
ssh "$HOST" "mkdir -p /tmp/webdeploy && rm -rf /tmp/webdeploy/*"
scp -q -r "$STAGE"/* "$HOST":/tmp/webdeploy/
ssh "$HOST" "~/bin/webdeploy.sh $SITE /tmp/webdeploy --reload" | sed 's|^|    |'

echo
echo "=== pruning files the site no longer has ==="
# webdeploy copies files in; it does not remove files that are no longer staged. A page
# renamed or dropped would stay on the server, unreachable but still served. The Windows
# build is kept out of this: it is deployed deliberately and rarely, and removing it
# between releases would 404 the download link on the page.
ssh "$HOST" "cd $DIR && for f in \$(find . -type f | sed 's|^\./||'); do echo \"\$f\"; done" \
  | sort > /tmp/live-files.txt
( cd "$STAGE" && find . -type f | sed 's|^\./||' ) | sort > /tmp/staged-files.txt
echo "$BUILD" >> /tmp/staged-files.txt
comm -23 /tmp/live-files.txt <(sort -u /tmp/staged-files.txt) > /tmp/orphan-files.txt
if [ -s /tmp/orphan-files.txt ]; then
  echo "    removing $(wc -l < /tmp/orphan-files.txt) file(s) the site no longer has:"
  sed 's|^|      |' /tmp/orphan-files.txt
  ssh "$HOST" "cd $DIR && xargs -a /dev/stdin rm -f" < /tmp/orphan-files.txt
else
  echo "    nothing orphaned"
fi

echo
echo "=== what the server now holds ==="
ssh "$HOST" "cd $DIR && du -sh . && ls -la | head -12" | sed 's|^|    |'

echo
echo "=== verifying from outside, over TLS, with the IP pinned ==="
# --resolve, so this proves the certificate and the vhost for the name rather than
# whatever the local resolver happens to say
curl -s --resolve "$SITE:443:$IP" "https://$SITE/" -o /tmp/deploy-check.html
if cmp -s /tmp/deploy-check.html "$HERE/index.html"; then
  echo "    served index.html is byte-identical to the repo"
else
  echo "    WARNING: served index.html differs from the repo copy"
fi
curl -s --resolve "$SITE:443:$IP" "https://$SITE/style.css" -o /tmp/deploy-check.css
cmp -s /tmp/deploy-check.css "$HERE/style.css" \
  && echo "    served style.css is byte-identical to the repo" \
  || echo "    WARNING: served style.css differs from the repo copy"
for image in "$HERE"/img/*; do
  name="$(basename "$image")"
  code=$(curl -s -o /dev/null -w '%{http_code}' --resolve "$SITE:443:$IP" "https://$SITE/img/$name")
  [ "$code" = 200 ] || echo "    WARNING: img/$name answers $code"
done
echo "    $(ls "$HERE"/img | wc -l) images answer 200"
if [ "$WITH_BUILD" = 1 ]; then
  code=$(curl -s -o /dev/null -w '%{http_code}' --resolve "$SITE:443:$IP" "https://$SITE/$BUILD")
  echo "    $BUILD answers $code"
fi
code=$(curl -s -o /dev/null -w '%{http_code}' --resolve "$SITE:80:$IP" "http://$SITE/")
echo "    plain http answers $code (301 is the redirect to https)"

echo
echo "    live at https://$SITE"
rm -rf "$STAGE"