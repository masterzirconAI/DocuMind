from fastapi import APIRouter

from app.api.v1.routers import (
    ai,
    auth,
    document_types,
    documents,
    folders,
    health,
    insights,
    integrations,
    licensing,
    lina,
    objects,
    pilot,
    platform,
    sharing,
    splitting,
    support,
    users,
    views,
    workflows,
)

api_router = APIRouter()
for module in (health, auth, platform, pilot, users, folders, document_types, splitting, documents, insights, views, objects, ai, lina, workflows, sharing, integrations, licensing, support):
    api_router.include_router(module.router)
