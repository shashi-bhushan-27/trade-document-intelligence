from fastapi import FastAPI

app = FastAPI(
    title="Trade Document Intelligence API",
    description="Backend API for OCR and trade document processing",
    version="1.0.0"
)


@app.get("/")
def root():
    return {
        "message": "Trade Document Intelligence API is running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }