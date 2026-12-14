from fastapi import FastAPI

app = FastAPI(
    title="JobTracker",
    description="Track job applications and analyze job ads with an LLM.",
    version="0.1.0",
)


@app.get("/health")
def health() -> dict[str, str]:
    """Simple liveness check used to confirm the API is running."""
    return {"status": "healthy"}
