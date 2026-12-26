FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive
ARG TERRARIA_VERSION=1462

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    git \
    unzip \
    libicu-dev \
    libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Download official Terraria Dedicated Server (Linux)
RUN curl -fsSL "https://terraria.org/api/download/pc-dedicated-server/terraria-server-${TERRARIA_VERSION}.zip" -o /tmp/terraria.zip \
    && unzip -q /tmp/terraria.zip -d /tmp/terraria \
    && cp -r "/tmp/terraria/${TERRARIA_VERSION}/Linux/." /app/terraria/ \
    && chmod +x /app/terraria/TerrariaServer.bin.x86_64 \
    && rm -rf /tmp/terraria.zip /tmp/terraria

# Download latest playit.gg Linux CLI binary
RUN curl -fsSL "https://github.com/playit-cloud/playit-agent/releases/latest/download/playit-cli-linux-amd64" -o /usr/local/bin/playit \
    || curl -fsSL "https://github.com/playit-cloud/playit-agent/releases/download/v0.15.26/playit-linux-amd64" -o /usr/local/bin/playit \
    && chmod +x /usr/local/bin/playit

# Directories for worlds and playit state
RUN mkdir -p /data/worlds /root/.config/playit_gg

COPY entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

CMD ["/app/entrypoint.sh"]
