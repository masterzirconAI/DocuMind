"""Import every model so Alembic and the mapper registry see the full schema."""

from app.models.agents import AIAgent
from app.models.ai import (
    AIModelPrice,
    AIPrompt,
    AIPromptTest,
    AIPromptVersion,
    AIProvider,
    AIUsageEvent,
    PromptStatus,
    ProviderKind,
)
from app.models.announcement import Announcement, AnnouncementRecipient
from app.models.assignment import Assignment
from app.models.audit import AuditLog, Notification
from app.models.automation import EventRule, EventRuleRun
from app.models.catalog import InstallationStatus, SocleInstallation, SocleInstallationItem
from app.models.certification import DocumentCertification
from app.models.commerce import BillingEntry, Invoice, LicenceRequest, ModulePrice, UserImportJob, UserModuleLicence
from app.models.discussion import Discussion, DiscussionMessage
from app.models.ged import (
    Document,
    DocumentComment,
    DocumentMetadataValue,
    DocumentRelation,
    DocumentRequest,
    DocumentStatus,
    DocumentTag,
    DocumentType,
    DocumentVersion,
    Folder,
    MetadataDataType,
    MetadataDefinition,
    OcrPage,
    ProcessingJob,
    StepStatus,
)
from app.models.identity import (
    ActionToken,
    Group,
    GroupMember,
    MembershipStatus,
    Permission,
    PlatformRole,
    Role,
    RolePermission,
    User,
    UserRole,
    UserSession,
    UserTenant,
)
from app.models.infrastructure import StorageHealthCheck, StorageOperation, SystemStorageConfig, TenantStorageProfile
from app.models.integrations import ApiKey, Connector, ConnectorItem, WebhookDelivery, WebhookEndpoint
from app.models.knowledge import DocumentChunk, LinaConversation, LinaMessage
from app.models.mobile import LoginChallenge, MobileDevice
from app.models.objects import BusinessObject, DocumentObjectLink, ObjectStatus, ObjectType
from app.models.organization import ServiceResourceShare, TenantService, TenantServiceMember
from app.models.projects import (
    Project,
    ProjectDailyNote,
    ProjectMember,
    ProjectMilestone,
    ProjectRisk,
    ProjectSprint,
    ProjectTask,
    ProjectTaskDependency,
    ResourceAssignment,
)
from app.models.rag import RagUsageLog
from app.models.reporting import Report  # noqa: E402
from app.models.risk import Risk, RiskReview, RiskSnapshot
from app.models.sharing import ExternalShare, ExternalShareAccess
from app.models.signature import SignatureRequest, SignatureSigner
from app.models.splitting import DocumentSplitProposal, SplitStatus
from app.models.sso import IdentityProvider, TenantIdentityProvider, UserIdentity
from app.models.support import SupportMessage, SupportTicket
from app.models.tenant import (
    LicenseGrant,
    SubscriptionPlan,
    SystemSetting,
    Tenant,
    TenantDomain,
    TenantModule,
    TenantQuota,
    TenantSetting,
    TenantStatus,
)
from app.models.views import DocumentView, UserPreference, ViewScope
from app.models.workflow import (
    InstanceStatus,
    TaskStatus,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowTask,
)

__all__ = [
    "Discussion", "DiscussionMessage",
    "AIAgent", "Project", "ProjectDailyNote", "ProjectMember", "ProjectMilestone", "ProjectRisk", "ProjectSprint",
    "ProjectTask", "ProjectTaskDependency", "ResourceAssignment",
    "SignatureRequest", "SignatureSigner", "TenantService", "TenantServiceMember", "ServiceResourceShare", "DocumentCertification",
    "InstallationStatus", "SocleInstallation", "SocleInstallationItem",
    "Invoice",
    "ActionToken",
    "DocumentRequest",
    "Report",
    "DocumentComment",
    "EventRule", "EventRuleRun",
    "BillingEntry", "LicenceRequest", "ModulePrice", "SupportMessage", "SupportTicket", "Announcement", "AnnouncementRecipient", "Risk", "RiskReview", "RiskSnapshot", "RagUsageLog",
    "LicenseGrant",
    "ApiKey", "Connector", "ConnectorItem", "WebhookDelivery", "WebhookEndpoint",
    "ExternalShare", "ExternalShareAccess",
    "InstanceStatus", "TaskStatus", "WorkflowDefinition", "WorkflowInstance", "WorkflowTask",
    "DocumentChunk", "LinaConversation", "LinaMessage",
    "DocumentSplitProposal", "SplitStatus",
    "AuditLog", "MobileDevice", "Notification", "Document", "DocumentMetadataValue", "DocumentRelation", "DocumentStatus",
    "DocumentTag", "DocumentType", "DocumentVersion", "Folder", "MetadataDataType", "MetadataDefinition",
    "OcrPage", "ProcessingJob", "StepStatus", "Group", "GroupMember", "LoginChallenge", "MembershipStatus", "Permission",
    "PlatformRole", "Role", "RolePermission", "User", "UserRole", "UserSession", "UserTenant",
    "SubscriptionPlan", "SystemSetting", "Tenant", "TenantDomain", "TenantModule", "TenantQuota", "TenantSetting",
    "TenantStatus", "BusinessObject", "DocumentObjectLink", "ObjectStatus", "ObjectType", "DocumentView",
    "UserPreference", "ViewScope", "AIModelPrice", "AIPrompt", "AIPromptTest", "AIPromptVersion", "AIProvider",
    "AIUsageEvent", "PromptStatus", "ProviderKind",
    "StorageHealthCheck", "StorageOperation", "SystemStorageConfig", "TenantStorageProfile", "IdentityProvider", "TenantIdentityProvider", "UserIdentity", "UserImportJob", "UserModuleLicence",
    "Assignment",
]
