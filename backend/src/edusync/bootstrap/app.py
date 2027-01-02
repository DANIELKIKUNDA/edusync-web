from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from edusync.shared.application.context import CapabilityDenied
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from edusync.shared.infrastructure.live_changes import LiveChangesMiddleware

from edusync.bootstrap.services import AppServices
from edusync.bootstrap.settings import Settings
from edusync.version import APP_VERSION
from edusync.modules.iam.api.router import router as auth_router
from edusync.modules.platform.api.router import router as platform_router
from edusync.modules.platform_team.api.router import router as platform_team_router
from edusync.modules.platform_health.api.router import router as platform_health_router
from edusync.modules.platform_audit.api.router import router as platform_audit_router
from edusync.modules.notifications_center.api.router import router as notifications_center_router
from edusync.modules.personnel.api.router import router as personnel_router
from edusync.modules.settings.api.router import router as settings_router
from edusync.modules.schooling.api.router import router as schooling_router
from edusync.modules.effectifs.api.router import router as effectifs_router
from edusync.modules.documents.api.router import router as documents_router
from edusync.modules.finance_checkout.api.router import router as finance_checkout_router
from edusync.modules.finance_recovery.api.router import router as finance_recovery_router
from edusync.modules.finance_cash.api.router import router as finance_cash_router
from edusync.modules.finance_reports.api.router import router as finance_reports_router
from edusync.modules.finance_controls.api.router import router as finance_controls_router
from edusync.modules.attendance.api.router import router as attendance_router
from edusync.modules.organisations.api.platform_router import router as organisations_platform_router
from edusync.modules.organisations.api.school_router import router as organisations_school_router
from edusync.modules.organisations.api.space_router import router as organisations_space_router
from edusync.modules.parents.api.parent_router import router as parent_router
from edusync.modules.school_openings.api.platform_router import router as school_openings_router
from edusync.modules.school_openings.api.public_router import router as ask_for_a_school_router
from edusync.modules.parents.api.school_router import router as parents_school_router
from edusync.modules.finance_agent.api.router import router as finance_agent_router
from edusync.modules.questions.api.network_router import organisation_router as organisation_questions_router, platform_router as platform_questions_router
from edusync.modules.questions.api.platform_router import router as question_training_router
from edusync.modules.questions.api.router import router as questions_router
from edusync.modules.finance_fee_tracking.api.router import router as finance_fee_tracking_router
from edusync.modules.stewardship.api.router import router as stewardship_router
from edusync.modules.audit.api.router import router as audit_router
from edusync.modules.notifications.api.router import router as notifications_router
from edusync.modules.sync.api.router import router as sync_router
from edusync.modules.communications.api.router import router as communications_router
from edusync.modules.migration_import.api.router import router as migration_import_router
from edusync.modules.access.api.router import router as access_router
from edusync.modules.setup.api.router import router as setup_router
from edusync.modules.alerts.api.router import router as supervision_router
from edusync.modules.subscriptions.api.router import router as subscriptions_router
from edusync.modules.school_modules.api.platform_router import router as school_modules_router
from edusync.modules.school_modules.api.pedagogy_router import router as pedagogy_router
from edusync.modules.pedagogy.api.router import router as pedagogy_referential_router
from edusync.modules.pedagogy.api.calendar import router as pedagogy_calendar_router
from edusync.modules.pedagogy.api.programmes import router as pedagogy_programmes_router
from edusync.modules.pedagogy.api.homework import router as pedagogy_homework_router
from edusync.modules.pedagogy.api.teaching import router as pedagogy_teaching_router
from edusync.modules.pedagogy.api.grades import router as pedagogy_grades_router
from edusync.modules.pedagogy.api.conduct_facts import router as pedagogy_conduct_router
from edusync.modules.pedagogy.api.results import router as pedagogy_results_router
from edusync.modules.pedagogy.api.bulletins import router as pedagogy_bulletins_router
from edusync.modules.pedagogy.api.model_changes import router as pedagogy_model_changes_router
from edusync.modules.pedagogy.api.proclamations import router as pedagogy_proclamations_router
from edusync.modules.pedagogy.api.honours import router as pedagogy_honours_router
from edusync.modules.pedagogy.api.e13 import router as pedagogy_e13_router
from edusync.modules.pedagogy.api.reprise import router as pedagogy_reprise_router
from edusync.modules.pedagogy.api.documents_offline import router as pedagogy_documents_offline_router
from edusync.modules.visibility.api.router import router as visibility_router
from edusync.modules.pedagogy.api.deliberations import router as pedagogy_deliberations_router
from edusync.modules.subscriptions.api.school_router import router as school_subscription_router
from edusync.modules.subscriptions.api.payment_webhooks import router as subscription_payment_webhooks_router
from edusync.shared.infrastructure.observability import CorrelationLoggingMiddleware, configure_logging
from edusync.shared.infrastructure.replay import ReplayContextMiddleware
from edusync.shared.infrastructure.security_headers import SecurityHeadersMiddleware
from edusync.shared.infrastructure.api_guard import ApiGuardMiddleware
from edusync.shared.infrastructure.monitor_head import MonitorHeadMiddleware
from edusync.shared.infrastructure.rate_limit import RateLimitMiddleware


def _exact_decimal_json() -> None:
    """Money is exact end to end: every Decimal leaves the API as a plain decimal string ("50000.00"),
    never a binary float. Applies to all routes returning dicts or models."""
    from decimal import Decimal
    from fastapi import encoders
    encoders.ENCODERS_BY_TYPE[Decimal] = lambda d: format(d, 'f')


def create_app(*, settings: Settings | None = None, services: AppServices | None = None) -> FastAPI:
    _exact_decimal_json()
    cfg = settings or Settings()
    configure_logging()
    app = FastAPI(title="EduSync Web API", version=APP_VERSION)
    app.state.services = services or AppServices.build(cfg)
    from edusync.adapters.document_archive import configure_storage
    configure_storage(getattr(app.state.services, "object_storage", None))
    # Resilience (N0/N1 hardening): an unavailable dependency is a 503 the client can retry, never a 500,
    # and the operator message names the component without leaking technical details.
    from sqlalchemy.exc import InterfaceError as _DbInterfaceError, OperationalError as _DbOperationalError
    from edusync.shared.infrastructure.object_storage import ObjectStorageError

    @app.exception_handler(_DbOperationalError)
    @app.exception_handler(_DbInterfaceError)
    async def database_unavailable_handler(request, exc):
        request.state.error_type, request.state.error_message = f"Base de données indisponible ({type(exc).__name__})", str(exc)
        return JSONResponse(status_code=503, headers={"Retry-After": "5"},
                            content={"detail": "Service momentanément indisponible (base de données). Réessayez dans un instant."})

    @app.exception_handler(ObjectStorageError)
    async def storage_unavailable_handler(request, exc):
        request.state.error_type, request.state.error_message = "Stockage indisponible", str(exc)
        return JSONResponse(status_code=503, headers={"Retry-After": "10"},
                            content={"detail": "Stockage des documents momentanément indisponible. Réessayez dans un instant."})

    # Owner report 2026-11-06: every refusal reaches the school in French (« Positive due amount required… » was shown).
    from fastapi.exception_handlers import http_exception_handler as _default_http_handler
    from starlette.exceptions import HTTPException as _StarletteHTTPException
    from edusync.shared.user_messages import to_french

    @app.exception_handler(_StarletteHTTPException)
    async def french_http_exception_handler(request, exc):
        detail = exc.detail
        if isinstance(detail, dict) and isinstance(detail.get("message"), str):
            french = {**detail, "message": to_french(detail["message"])}
        elif isinstance(detail, str):
            french = to_french(detail)
        else:
            french = detail
        if french != detail:
            import json as _json, logging as _logging
            _logging.getLogger("edusync").info(_json.dumps({"event": "user_message_translated", "path": request.url.path,
                                                           "status": exc.status_code, "original": str(detail)[:300]}))
            exc = _StarletteHTTPException(status_code=exc.status_code, detail=french, headers=getattr(exc, "headers", None))
        return await _default_http_handler(request, exc)

    # Architecture 2026-12-22: a refusal raised by the domain (RuleViolation) or a use case (NotFound) that a route does not
    # translate itself still reaches the school as its business answer (404 / 409 / 422, in French), never as a 500.
    from edusync.shared.application.errors import NotFound as _NotFound
    from edusync.shared.domain.errors import RuleViolation as _RuleViolation

    @app.exception_handler(_NotFound)
    @app.exception_handler(_RuleViolation)
    async def business_refusal_handler(request, exc):
        status = 404 if isinstance(exc, _NotFound) else exc.status
        return await french_http_exception_handler(request, _StarletteHTTPException(status_code=status, detail=str(exc)))

    @app.exception_handler(CapabilityDenied)
    async def capability_denied_handler(request, exc):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    # Innermost: HEAD answered like GET (no body) on the monitoring addresses only — UptimeRobot probes with HEAD.
    app.add_middleware(MonitorHeadMiddleware)
    # Cash protections (2026-11-27): an offline operation replayed later carries the moment it was really made.
    app.add_middleware(ReplayContextMiddleware)
    # Live changes (2026-11-01): after a successful school write, the school's screens are told which domains changed.
    app.add_middleware(LiveChangesMiddleware, redis_url=cfg.redis_url)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(ApiGuardMiddleware, max_body_bytes=cfg.api_max_body_bytes, max_query_bytes=cfg.api_max_query_bytes)
    app.add_middleware(CorrelationLoggingMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg.trusted_host_list)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "If-Match", "X-Device-Id", "X-EduSync-Replay", "X-EduSync-Made-At"],
        expose_headers=["Idempotent-Replayed", "ETag", "X-Correlation-ID", "X-EduSync-Space"],
    )

    @app.on_event("startup")
    def warm_up_database_pools() -> None:
        """Open the tenant/platform pools before the first user request, so the first login after a deploy
        or restart is not slowed by connection setup. Best effort: the API still starts if PostgreSQL is down."""
        from sqlalchemy import text as _sql
        for runtime in (getattr(app.state.services, "tenant_db", None), getattr(app.state.services, "platform_db", None)):
            try:
                with runtime.engine.connect() as conn:
                    conn.execute(_sql("SELECT 1"))
            except Exception:  # noqa: BLE001 — warm-up must never prevent startup
                pass

    @app.on_event("startup")
    def start_platform_alerts() -> None:
        """Alert evaluator (lot 2026-10): one evaluation per minute, one sender across API processes."""
        from edusync.adapters.postgres_platform_health_alerts import start_alert_loop
        try:
            start_alert_loop(app.state.services)
        except Exception:  # noqa: BLE001 — alerts must never prevent startup
            pass

    @app.on_event("startup")
    def start_school_supervision() -> None:
        """Vigie EduSync: capability-scoped business anomaly detection and lifecycle."""
        from edusync.adapters.postgres_alert_supervision import start_supervision_loop
        try:
            start_supervision_loop(app.state.services)
        except Exception:  # supervision must never prevent the school from opening
            pass

    @app.on_event("startup")
    def start_scheduled_reports() -> None:
        """Weekly / monthly / term reports sent automatically to the responsibles (owner, 2026-11-19)."""
        from edusync.adapters.postgres_digest_delivery import start_report_loop
        try:
            start_report_loop(app.state.services)
        except Exception:  # noqa: BLE001 — reports must never prevent startup
            pass

    @app.on_event("startup")
    def start_organisation_watch() -> None:
        """Once a day: what differs between the schools of an organisation (owner, 2026-12-27)."""
        from edusync.adapters.postgres_organisation_watch import start_watch_loop
        try:
            start_watch_loop(app.state.services)
        except Exception:  # noqa: BLE001 — the watch must never prevent startup
            pass

    @app.on_event("startup")
    def start_subscription_billing() -> None:
        """Commercial subscription deadlines: grace, limited access and overdue invoices."""
        from edusync.adapters.postgres_subscription_lifecycle import start_billing_loop
        try:
            start_billing_loop(app.state.services)
        except Exception:  # billing automation must never prevent startup
            pass

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        # POINT-5-DOCUMENTS-EXPORTS extends the certified Point 4D baseline without invalidating its health contract.
        return {"status": "ok", "lot": "POINT-4D-EFFECTIFS-DEPOTS"}

    app.include_router(auth_router, prefix="/api/v1/auth")
    app.include_router(platform_team_router, prefix="/api/v1/platform/team")
    app.include_router(platform_health_router, prefix="/api/v1/platform/system")
    app.include_router(platform_audit_router, prefix="/api/v1/platform/audit-log")
    from edusync.modules.communications.api.platform_router import router as platform_messaging_router
    from edusync.modules.communications.api.webhooks import router as provider_webhooks_router
    app.include_router(platform_messaging_router, prefix="/api/v1/platform/messaging")
    app.include_router(provider_webhooks_router, prefix="/api/v1/webhooks")
    app.include_router(notifications_center_router, prefix="/api/v1")
    app.include_router(school_modules_router, prefix="/api/v1/platform")
    app.include_router(organisations_platform_router, prefix="/api/v1/platform")
    app.include_router(organisations_space_router, prefix="/api/v1/organisation")
    app.include_router(organisation_questions_router, prefix="/api/v1/organisation")
    app.include_router(organisations_school_router, prefix="/api/v1/settings")
    app.include_router(school_openings_router, prefix="/api/v1/platform")
    app.include_router(platform_questions_router, prefix="/api/v1/platform")
    app.include_router(question_training_router, prefix="/api/v1/platform")
    app.include_router(ask_for_a_school_router, prefix="/api/v1")
    app.include_router(platform_router, prefix="/api/v1/platform")
    app.include_router(subscriptions_router, prefix="/api/v1/platform/billing")
    app.include_router(school_subscription_router, prefix="/api/v1/subscription")
    app.include_router(subscription_payment_webhooks_router, prefix="/api/v1/subscription-payments/webhooks")
    app.include_router(settings_router, prefix="/api/v1/settings")
    app.include_router(personnel_router, prefix="/api/v1/personnel")
    app.include_router(schooling_router, prefix="/api/v1/schooling")
    app.include_router(effectifs_router, prefix="/api/v1/effectifs")
    app.include_router(documents_router, prefix="/api/v1/documents")
    app.include_router(finance_checkout_router, prefix="/api/v1/finance/checkout")
    app.include_router(finance_recovery_router, prefix="/api/v1/finance/recovery")
    app.include_router(finance_cash_router, prefix="/api/v1/finance/cash")
    app.include_router(finance_reports_router, prefix="/api/v1/finance/reports")
    app.include_router(finance_controls_router, prefix="/api/v1/finance/controls")
    app.include_router(finance_agent_router, prefix="/api/v1/finance/agent")
    app.include_router(questions_router, prefix="/api/v1/questions")
    app.include_router(finance_fee_tracking_router, prefix="/api/v1/finance/fees")
    app.include_router(stewardship_router, prefix="/api/v1/stewardship")
    app.include_router(audit_router, prefix="/api/v1/audit")
    app.include_router(notifications_router, prefix="/api/v1/notifications")
    app.include_router(sync_router, prefix="/api/v1/sync")
    app.include_router(communications_router, prefix="/api/v1/communications")
    app.include_router(supervision_router, prefix="/api/v1")
    app.include_router(migration_import_router, prefix="/api/v1/import")
    app.include_router(access_router, prefix="/api/v1/access")
    app.include_router(setup_router, prefix="/api/v1/setup")
    app.include_router(pedagogy_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_referential_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_calendar_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_programmes_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_teaching_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_homework_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_grades_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_results_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_bulletins_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_model_changes_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_proclamations_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_honours_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_e13_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_reprise_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_documents_offline_router, prefix="/api/v1/pedagogy")
    app.include_router(visibility_router, prefix="/api/v1")
    app.include_router(pedagogy_deliberations_router, prefix="/api/v1/pedagogy")
    app.include_router(pedagogy_conduct_router, prefix="/api/v1/pedagogy")
    app.include_router(attendance_router, prefix="/api/v1/pedagogy/attendance")
    app.include_router(parent_router, prefix="/api/v1/parent")
    app.include_router(parents_school_router, prefix="/api/v1/parents")
    return app
