import uvicorn
import os

if __name__ == "__main__":
    # Allow port to be overriden by environment variable (useful for cloud deployments)
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    
    print(f"Starting F&O Analytics Dashboard Server on http://{host}:{port}")
    uvicorn.run("app.main:app", host=host, port=port, reload=True)
