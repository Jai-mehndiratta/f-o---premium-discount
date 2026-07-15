import uvicorn
import os

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    # Disable reload in production (enabled in dev for hot-reload)
    use_reload = os.environ.get("ENV", "dev") == "dev"

    print(f"Starting F&O Analytics Dashboard Server on http://{host}:{port}")
    uvicorn.run("app.main:app", host=host, port=port, reload=use_reload)

# Trigger redeploy

