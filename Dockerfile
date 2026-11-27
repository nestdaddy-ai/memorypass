# Runs the memorypass MCP server over stdio. Mount your data folder to keep it:
#   docker run -i --rm -v ~/.memorypass:/data memorypass
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .
ENV MEMORYPASS_HOME=/data
VOLUME ["/data"]
ENTRYPOINT ["memorypass", "serve"]
