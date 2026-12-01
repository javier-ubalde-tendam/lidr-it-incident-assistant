from fastapi import FastAPI

app = FastAPI(title="Incident Assistant")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
