# main.py
import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.hello_route import router as hello_router
from app.routes.db_route import router as db_router
from app.routes.user_route import router as user_router
from app.routes.auth_route import router as auth_router
from app.routes.grave_route import router as grave_router
from app.routes.role_route import router as role_router
from app.routes.platform_log_route import router as platform_log_router

load_dotenv()

DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://192.168.0.144:3000",
    "https://python-graveyard-frontend.vercel.app",
    "https://python-graveyard-frontend-5ntajmkcw.vercel.app",
    "https://surtee.sidatsuite.com",
    "https://surtee.sidat.net",
]

raw_origins = os.getenv("CORS_ORIGINS", "")
cors_origins = [
    origin.strip().rstrip("/")
    for origin in raw_origins.split(",")
    if origin.strip()
] or DEFAULT_CORS_ORIGINS

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(hello_router)
app.include_router(db_router)
app.include_router(user_router)
app.include_router(auth_router)
app.include_router(grave_router)
app.include_router(role_router)
app.include_router(platform_log_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
