FROM opaqra-isolated-agent:local
USER root
WORKDIR /app
RUN python -m pip install --no-cache-dir 'mcp>=1.29,<2'
COPY controller.py mcp_server.py test_mcp.py test_controller.py /app/
CMD ["python", "/app/mcp_server.py"]
