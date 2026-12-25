import os
import uvicorn

if __name__ == "__main__":
    # Alwaysdata inyecta ALWAYSDATA_HTTPD_IP / ALWAYSDATA_HTTPD_PORT (o PORT)
    is_alwaysdata = os.getenv("ALWAYSDATA_HTTPD_PORT") is not None or os.getenv("PORT") is not None
    if is_alwaysdata:
        host = os.getenv("ALWAYSDATA_HTTPD_IP", os.getenv("IP", "0.0.0.0"))
        port = int(os.getenv("ALWAYSDATA_HTTPD_PORT", os.getenv("PORT", 8000)))
    else:
        host = os.getenv("HOST", "127.0.0.1")
        port = int(os.getenv("PORT", 8000))
    print(f"Iniciando Gymkana Hub en http://{host}:{port}")
    uvicorn.run("backend.main:app", host=host, port=port, reload=False, log_level="warning")
