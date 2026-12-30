# Pod RunPod per Kairos: llama-server CUDA + i linguaggi del benchmark Aider Polyglot + uv.
# Nessun segreto qui: chiavi e codice di Kairos arrivano a runtime (variabili del pod).
# b10298: la build pubblicata più vicina alla b10299 del 5060.
ARG LLAMA_TAG=server-cuda-b10298
FROM ghcr.io/ggml-org/llama.cpp:${LLAMA_TAG}

ENV DEBIAN_FRONTEND=noninteractive
# Come il Dockerfile del benchmark Aider (aider/benchmark/Dockerfile), sopra CUDA.
RUN apt-get update && apt-get install -y --no-install-recommends \
        software-properties-common gpg-agent curl git ca-certificates build-essential \
        cmake libboost-all-dev libtbb-dev openjdk-21-jdk \
    && add-apt-repository -y ppa:deadsnakes/ppa && apt-get update \
    && apt-get install -y --no-install-recommends python3.11 python3.11-venv python3.11-dev python3-pip \
    && update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://golang.org/dl/go1.21.5.linux-amd64.tar.gz | tar -C /usr/local -xz
ENV PATH="/usr/local/go/bin:/root/.cargo/bin:/root/.local/bin:${PATH}"

RUN curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal

RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /npm-install && cd /npm-install && npm init -y && npm install \
        jest@29.7.0 @babel/core@7.25.2 @exercism/babel-preset-javascript@0.2.1 \
        @exercism/eslint-config-javascript@0.6.0 @types/jest@29.5.12 @types/node@20.12.12 \
        babel-jest@29.6.4 core-js@3.37.1 eslint@8.49.0

RUN curl -LsSf https://astral.sh/uv/install.sh | sh

WORKDIR /workspace
# L'immagine base parte con llama-server: qui si sceglie a mano (avvio del pod).
ENTRYPOINT []
CMD ["sleep", "infinity"]
