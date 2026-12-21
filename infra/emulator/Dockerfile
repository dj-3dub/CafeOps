# AWS Emulator, built from a pinned, checksum-verified package.
# AWS does not publish an image; this follows the Dockerfile in the AWS Emulator
# user guide, with the version pinned. See docs/decisions/0007-aws-emulator.md.
#
# To upgrade: pick a version from
#   https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/versions.json
# then update EMULATOR_VERSION and both checksums, and run CI.
FROM public.ecr.aws/amazonlinux/amazonlinux:2023-minimal

ARG EMULATOR_VERSION=1.0.1348
ARG SHA256_X86_64=ecf25bebc07e8850ca332c870e8b645ef17f38dde374a00a2a5354e33b90ff30
ARG SHA256_AARCH64=8e6ec63bfd90aa206ae8a2d2e2a5c5e52abfb87d38d8f7597119c1fe35babad0

RUN set -eu; \
    arch="$(uname -m)"; \
    case "$arch" in \
      x86_64)  sha="$SHA256_X86_64" ;; \
      aarch64) sha="$SHA256_AARCH64" ;; \
      *) echo "unsupported architecture: $arch" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/aws-emulator.rpm \
      "https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/aws-emulator-${EMULATOR_VERSION}-1-${arch}.rpm"; \
    echo "${sha}  /tmp/aws-emulator.rpm" | sha256sum -c -; \
    rpm -i /tmp/aws-emulator.rpm; \
    rm /tmp/aws-emulator.rpm

# Bind all interfaces inside the container; docker-compose.yml publishes the
# port on 127.0.0.1 only.
ENV EMULATOR_BIND_ADDRESS=0.0.0.0
ENTRYPOINT ["aws-emulator"]
