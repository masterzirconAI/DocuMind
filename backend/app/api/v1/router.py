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
    lina,
    objects,
    platform,
    sharing,
    splitting,
    users,
    views,
    workflows,
)

api_router = APIRouter()
for module in (health, auth, platform, users, folders, document_types, splitting, documents, insights, views, objects, ai, lina, workflows, sharing, integrations):
    api_router.include_router(module.router)
