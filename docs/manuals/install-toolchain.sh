#!/bin/sh
# Local source build; package inventory is verified separately.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  git=1:2.39.5-0+deb12u3 \
  python3=3.11.2-1+b1 \
  pandoc=2.17.1.1-2~deb12u1 \
  texlive-xetex=2022.20230122-3 \
  texlive-latex-extra=2022.20230122-4 \
  texlive-fonts-recommended=2022.20230122-3 \
  lmodern=2.005-1 \
  librsvg2-bin=2.54.7+dfsg-1~deb12u2 \
  poppler-utils=22.12.0-2+deb12u3
rm -rf /var/lib/apt/lists/*
