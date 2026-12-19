from fastapi import APIRouter

from app.api.v1.routers import (
    ai,
    auth,
    automation,
    certification,
    collaboration,
    document_actions,
    document_types,
    documents,
    folders,
    groups,
    health,
    insights,
    integrations,
    licensing,
    lina,
    objects,
    pilot,
    platform,
    reports,
    retention,
    services,
    sharing,
    signatures,
    splitting,
    support,
    users,
    victor,
    views,
    workflows,
)

api_router = APIRouter()
for module in (health, auth, platform, pilot, users, folders, document_types, splitting, document_actions, documents, insights, views, objects, ai, lina, workflows, sharing, integrations, licensing, support, victor, automation, groups, collaboration, reports, retention, signatures, services, certification):
    api_router.include_router(module.router)
