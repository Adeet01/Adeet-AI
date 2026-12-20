"""
Adeet AI — Universal Application, Web & Device Control Engine
Modular 250-slot Registry + Discovery + Lazy Schemas + 4-Tier Safest Execution Router +
Risk/Approval Engine + Automation Builder + Audit Logging.
"""

from typing import Optional

from core.universal_control.registry_manager import RegistryManager
from core.universal_control.schema_loader import SchemaLoader
from core.universal_control.capability_resolver import CapabilityResolver
from core.universal_control.app_discovery import search_apps
from core.universal_control.security import AuditLogger, ConfirmationService, PermissionManager
from core.universal_control.execution_router import UniversalExecutionRouter
from core.universal_control.automation_builder import UniversalAutomationBuilder
from core.universal_control.executors.api_executor import ApiExecutor
from core.universal_control.executors.browser_executor import BrowserExecutor
from core.universal_control.executors.desktop_executor import DesktopExecutor
from core.universal_control.executors.android_executor import AndroidExecutor


class UniversalAppController:
    def __init__(
        self,
        platform_store,
        social_oauth=None,
        gmail_engine=None,
        youtube_engine=None,
        youtube_publisher=None,
        instagram_engine=None,
        reddit_engine=None,
        github_engine=None,
        smart_home_engine=None,
        automation_engine=None,
        live_browser_service=None,
        system_controller=None,
        obscura_status_fn=None,
        obscura_runner=None,
        memory_engine=None,
        registry_path: Optional[str] = None,
        custom_path: Optional[str] = None,
        schema_dir: Optional[str] = None,
        custom_schema_dir: Optional[str] = None,
    ):
        self.registry = RegistryManager(registry_path=registry_path, custom_path=custom_path)
        self.schemas = SchemaLoader(schema_dir=schema_dir, custom_schema_dir=custom_schema_dir)
        self.resolver = CapabilityResolver(
            social_oauth=social_oauth,
            platform_store=platform_store,
            smart_home=smart_home_engine,
            github_engine=github_engine,
            obscura_status_fn=obscura_status_fn,
        )
        self.permissions = PermissionManager(store=platform_store)
        self.confirmations = ConfirmationService(store=platform_store)
        self.audit = AuditLogger(store=platform_store)
        self.api_executor = ApiExecutor(
            social_oauth=social_oauth,
            gmail_engine=gmail_engine,
            youtube_engine=youtube_engine,
            youtube_publisher=youtube_publisher,
            instagram_engine=instagram_engine,
            reddit_engine=reddit_engine,
            github_engine=github_engine,
            smart_home_engine=smart_home_engine,
            platform_store=platform_store,
            automation_engine=automation_engine,
        )
        self.browser_executor = BrowserExecutor(live_browser_service=live_browser_service, obscura_runner=obscura_runner)
        self.desktop_executor = DesktopExecutor(system_controller=system_controller)
        self.android_executor = AndroidExecutor()
        self.router = UniversalExecutionRouter(
            registry=self.registry,
            schema_loader=self.schemas,
            resolver=self.resolver,
            permission_mgr=self.permissions,
            confirmation_svc=self.confirmations,
            audit_logger=self.audit,
            api_executor=self.api_executor,
            browser_executor=self.browser_executor,
            desktop_executor=self.desktop_executor,
            android_executor=self.android_executor,
            memory_engine=memory_engine,
        )
        self.workflows = UniversalAutomationBuilder(store=platform_store, router=self.router)

    def search_apps(self, query: str, user_id=None, platform: str = "windows", limit: int = 3):
        return search_apps(query, self.registry, resolver=self.resolver, user_id=user_id, platform=platform, limit=limit)
