from fastapi import APIRouter

from app.api.v1.routers import (
    agents,
    ai,
    auth,
    automation,
    certification,
    collaboration,
    document_actions,
    document_types,
    documents,
    domains,
    folders,
    groups,
    health,
    infrastructure,
    insights,
    integrations,
    licensing,
    lina,
    objects,
    pilot,
    platform,
    projects,
    reports,
    retention,
    services,
    sharing,
    signatures,
    smtp,
    splitting,
    sso,
    support,
    tenant_storage,
    users,
    victor,
    views,
    workflows,
)

api_router = APIRouter()
for module in (health, auth, sso, smtp, tenant_storage, platform, pilot, domains, users, folders, document_types, splitting, document_actions, documents, insights, views, objects, ai, lina, workflows, sharing, integrations, licensing, support, victor, automation, groups, collaboration, reports, retention, signatures, services, certification, projects, agents, infrastructure):
    api_router.include_router(module.router)
