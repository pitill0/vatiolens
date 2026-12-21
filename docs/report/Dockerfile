FROM docker.io/library/debian:bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    make pandoc texlive-xetex texlive-latex-extra \
    texlive-fonts-recommended lmodern \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /work
