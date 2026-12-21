# Local source build; exact package inventory is authoritative.
FROM --platform=linux/amd64 docker.io/library/node@sha256:a9d1a8d55c021ed343f07bf360b214da01a663c00e1ea1ab925e64b296611a31
COPY install-toolchain.sh toolchain-packages.txt verify-toolchain.sh /tmp/docs-toolchain/
RUN sh /tmp/docs-toolchain/install-toolchain.sh && sh /tmp/docs-toolchain/verify-toolchain.sh && rm -rf /tmp/docs-toolchain
WORKDIR /work
ENV HOME=/tmp LANG=C.UTF-8
