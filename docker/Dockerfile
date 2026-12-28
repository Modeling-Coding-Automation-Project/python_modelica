FROM ubuntu:26.04

COPY install_environment_for_docker.sh /

ARG INSTALL_SYSTEM_FFMPEG=0
RUN chmod +x /install_environment_for_docker.sh && \
    /install_environment_for_docker.sh

ENV PATH="/opt/venv_python/bin:${PATH}"
WORKDIR /workspace
EXPOSE 5000 5001 5002
