"""Offline FastAPI application for feedback operations and historical/live dashboards."""
from __future__ import annotations

import logging
import ipaddress
import sys
import uuid
import csv
import hashlib
import io
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from .config import APISettings
from .auth import (
    can_access_region, get_current_principal, require_allowed_origin,
    require_csrf, require_region_access,
)
from .engine import EngineManager, load_engine_without_rebuild
from .services.feedback_prediction import FeedbackInputError
from .schemas import (
    AuthMeResponse, FeedbackCreateRequest, FeedbackPage, FeedbackPreviewResponse,
    FeedbackPredictionResponse, FeedbackResponse, FeedbackUploadResult,
    HealthLiveResponse, HealthReadyResponse, LoginRequest, LoginResponse, LogoutResponse,
    EmergingIssuePage, ModelPerformanceResponse, OverviewResponse, OwnerRoutingDashboardResponse,
    EmergingIssueResponse, StoreListResponse, StoreResponse, UserResponse,
    WeeklyBriefPage, WeeklyBriefResponse,
)
from .storage import SQLiteAuthStore, SQLiteFeedbackStore
from .storage.sqlite_store import IdempotencyConflict
from .services.authentication import (
    AuthenticationService, InvalidCredentials, InvalidCSRF, LoginRateLimited,
)

LOGGER = logging.getLogger("zenith.api")
MAX_UPLOAD_BYTES = 1_048_576
MAX_UPLOAD_ROWS = 500
SESSION_COOKIE = "zenith_session"
CSRF_COOKIE = "zenith_csrf"


def is_loopback_request(request: Request) -> bool:
    """Return true only when the direct ASGI client address is loopback."""
    client = request.scope.get("client")
    if not client:
        return False
    try:
        return ipaddress.ip_address(str(client[0]).split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def create_app(
    settings: APISettings | None = None,
    engine_loader: Callable[[APISettings], object] | None = None,
    local_client_check: Callable[[Request], bool] | None = None,
) -> FastAPI:
    """Build an app with explicit settings and injectable engine loading for tests."""
    active_settings = settings or APISettings.from_environment()
    loader = engine_loader or load_engine_without_rebuild
    local_check = local_client_check or is_loopback_request
    manager = EngineManager(active_settings, loader)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine_manager = manager
        app.state.feedback_prediction_service = None
        app.state.feedback_store = None
        app.state.auth_store = None
        app.state.auth_service = None
        app.state.dashboard_data_service = None
        app.state.dashboard_data_error = None
        app.state.storage_error = None
        await run_in_threadpool(manager.initialize)
        try:
            store = SQLiteFeedbackStore(active_settings.app_data_dir / "zenith_live.sqlite3")
            await run_in_threadpool(store.initialize)
            app.state.feedback_store = store
            auth_store = SQLiteAuthStore(active_settings.app_data_dir / "zenith_live.sqlite3")
            await run_in_threadpool(auth_store.initialize)
            app.state.auth_store = auth_store
            app.state.auth_service = AuthenticationService(
                auth_store,
                session_lifetime_seconds=active_settings.session_max_age_seconds,
                fail_threshold=active_settings.login_fail_threshold,
                fail_window_seconds=active_settings.login_window_seconds,
                lockout_seconds=active_settings.login_lockout_seconds,
            )
        except Exception as exc:
            app.state.storage_error = f"Application storage initialization failed ({type(exc).__name__})"
            LOGGER.exception("Application storage initialization failed")
        if manager.ready and hasattr(manager.engine, "predict_one") and hasattr(manager.engine, "taxonomy"):
            try:
                from .services import FeedbackPredictionService

                app.state.feedback_prediction_service = FeedbackPredictionService(manager.engine)
            except Exception as exc:
                manager.engine = None
                manager.startup_error = f"Prediction service initialization failed ({type(exc).__name__})"
                LOGGER.exception("Prediction service startup failed")
        try:
            yield
        finally:
            manager.engine = None
            app.state.feedback_prediction_service = None
            app.state.feedback_store = None
            app.state.auth_store = None
            app.state.auth_service = None
            app.state.dashboard_data_service = None

    app = FastAPI(
        title="ZENITH RT-05 Voice-of-Store API",
        version="0.1.0",
        description="Offline dashboard API combining immutable historical data with separately stored live feedback.",
        lifespan=lifespan,
    )
    app.state.settings = active_settings
    app.state.engine_manager = manager
    app.state.local_client_check = local_check
    app.state.dashboard_data_service = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(active_settings.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        # The frontend sends the standard Idempotency-Key header. Keep the
        # historical X-prefixed spelling allowed for existing local clients.
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Idempotency-Key", "X-Idempotency-Key", "X-CSRF-Token"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"error": {
                "code": "validation_error",
                "message": "Request validation failed",
                "details": jsonable_encoder([
                    {key: item[key] for key in ("loc", "msg", "type") if key in item}
                    for item in exc.errors()
                ]),
                "request_id": getattr(request.state, "request_id", "unknown"),
            }},
        )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception):
        LOGGER.exception("Unhandled API error request_id=%s", getattr(request.state, "request_id", "unknown"))
        return JSONResponse(
            status_code=500,
            content={"error": {
                "code": "internal_error",
                "message": "An internal service error occurred",
                "details": None,
                "request_id": getattr(request.state, "request_id", "unknown"),
            }},
        )

    def user_response(user: dict) -> UserResponse:
        return UserResponse(
            user_id=user["user_id"], name=user["name"], email=user["email"],
            role=user["role"], assigned_region=user["assigned_region"],
        )

    @app.post("/v1/auth/login", response_model=LoginResponse, tags=["authentication"])
    def login(payload: LoginRequest, request: Request, response: Response):
        if not local_check(request):
            raise HTTPException(status_code=403, detail="API is restricted to local development")
        require_allowed_origin(request)
        service = request.app.state.auth_service
        if service is None:
            raise HTTPException(status_code=503, detail="Authentication storage is unavailable")
        client = request.scope.get("client")
        client_ip = str(client[0]) if client else "unknown"
        try:
            session = service.login(payload.username, payload.password.get_secret_value(), client_ip)
        except InvalidCredentials as exc:
            raise HTTPException(status_code=401, detail="Invalid email or password") from exc
        except LoginRateLimited as exc:
            raise HTTPException(status_code=429, detail="Login temporarily unavailable; try again later") from exc
        secure = active_settings.session_cookie_secure
        same_site = active_settings.session_cookie_samesite
        response.set_cookie(SESSION_COOKIE, session.token, max_age=active_settings.session_max_age_seconds,
                            httponly=True, secure=secure, samesite=same_site, path="/")
        response.set_cookie(CSRF_COOKIE, session.csrf_token, max_age=active_settings.session_max_age_seconds,
                            httponly=False, secure=secure, samesite=same_site, path="/")
        return LoginResponse(
            user=user_response(session.user), authenticated=True,
            session_expires_at=session.expires_at, csrf_token=session.csrf_token,
        )

    @app.get("/v1/auth/me", response_model=AuthMeResponse, tags=["authentication"])
    def auth_me(request: Request, principal: dict = Depends(get_current_principal)):
        csrf = request.cookies.get(CSRF_COOKIE)
        if csrf:
            try:
                request.app.state.auth_service.validate_csrf(principal, csrf)
            except InvalidCSRF:
                csrf = None
        return AuthMeResponse(**user_response(principal).model_dump(), csrf_token=csrf)

    @app.post("/v1/auth/logout", response_model=LogoutResponse, tags=["authentication"])
    def logout(request: Request, response: Response, principal: dict = Depends(get_current_principal)):
        require_csrf(request, principal)
        request.app.state.auth_service.logout(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/", httponly=True,
                               secure=active_settings.session_cookie_secure,
                               samesite=active_settings.session_cookie_samesite)
        response.delete_cookie(CSRF_COOKIE, path="/", httponly=False,
                               secure=active_settings.session_cookie_secure,
                               samesite=active_settings.session_cookie_samesite)
        return LogoutResponse()

    @app.get("/v1/stores", response_model=StoreListResponse, tags=["stores"])
    def list_stores(
        request: Request,
        region: str | None = None,
        principal: dict = Depends(get_current_principal),
    ):
        """Return only the store selection options visible to the current role."""
        current: EngineManager = request.app.state.engine_manager
        if not current.ready or current.engine.stores is None:
            raise HTTPException(status_code=503, detail="Store metadata is unavailable")
        if principal["role"] == "regional_manager":
            if region is not None and region != principal["assigned_region"]:
                raise HTTPException(status_code=403, detail="Requested region is outside the user's assigned region")
            region = principal["assigned_region"]
        frame = current.engine.stores
        if region is not None:
            frame = frame[frame["region"].astype(str).eq(region)]
        items = [
            StoreResponse(
                store_id=str(row.store_id), store_name=str(row.store_name), city=str(row.city),
                state=str(row.state), region=str(row.region), format=str(row.format),
            )
            for row in frame.itertuples(index=False)
        ]
        return StoreListResponse(items=items, total=len(items))

    @app.get("/v1/overview", response_model=OverviewResponse, tags=["dashboard"])
    def get_overview(
        request: Request,
        region: str | None = None,
        week_start: str | None = None,
        store_id: str | None = None,
        severity: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
        channel: str | None = None,
        source: str = Query(default="all", pattern="^(historical|live|all)$"),
        principal: dict = Depends(get_current_principal),
    ):
        validate_week_start(week_start)
        service = dashboard_data(request)
        filters = scoped_filters(principal, {"region": region, "week_start": week_start, "store_id": store_id,
                                             "severity": severity, "channel": channel}, service)
        values = service.overview(source, filters)
        return OverviewResponse(
            filters={"region": filters.get("region") or "All Regions", "week_start": week_start or "All Weeks",
                     "store_id": store_id or "All Stores", "severity": severity or "All Severities",
                     "channel": filters.get("channel") or "All Channels", "source": source},
            evaluation_scope="dashboard_counts_not_model_evaluation", evaluation_metrics=None, **values,
        )

    @app.get("/v1/emerging-issues", response_model=EmergingIssuePage, tags=["dashboard"])
    def get_emerging_issues(
        request: Request,
        region: str | None = None,
        week_start: str | None = None,
        store_id: str | None = None,
        severity: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
        channel: str | None = None,
        source: str = Query(default="historical", pattern="^(historical|live|all)$"),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: dict = Depends(get_current_principal),
    ):
        validate_week_start(week_start)
        if source == "live":
            return EmergingIssuePage(items=[], limit=limit, offset=offset, total=0, next_offset=None)
        service = dashboard_data(request)
        filters = scoped_filters(principal, {"region": region, "week_start": week_start, "store_id": store_id,
                                             "severity": severity, "channel": channel}, service)
        records = service.emerging_issues(filters)
        page = records[offset:offset + limit]
        return EmergingIssuePage(items=page, limit=limit, offset=offset, total=len(records),
                                 next_offset=offset + len(page) if offset + len(page) < len(records) else None)

    @app.get("/v1/owner-routing", response_model=OwnerRoutingDashboardResponse, tags=["dashboard"])
    def get_owner_routing(
        request: Request,
        region: str | None = None,
        week_start: str | None = None,
        store_id: str | None = None,
        severity: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
        actionable: bool | None = None,
        channel: str | None = None,
        search: str | None = Query(default=None, max_length=200),
        source: str = Query(default="all", pattern="^(historical|live|all)$"),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: dict = Depends(get_current_principal),
    ):
        validate_week_start(week_start)
        service = dashboard_data(request)
        filters = scoped_filters(principal, {"region": region, "week_start": week_start, "store_id": store_id,
                                             "severity": severity, "actionable": actionable,
                                             "channel": channel, "search": search}, service)
        return OwnerRoutingDashboardResponse(**service.owner_routing(source, filters, limit, offset))

    @app.get("/v1/weekly-briefs", response_model=WeeklyBriefPage, tags=["dashboard"])
    def get_weekly_briefs(
        request: Request,
        region: str | None = None,
        week_start: str | None = None,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: dict = Depends(get_current_principal),
    ):
        validate_week_start(week_start)
        service = dashboard_data(request)
        if not service.bundle.briefs_bundle:
            raise HTTPException(status_code=503, detail="Regional weekly brief artifact is unavailable; regenerate it with FULL_CODE/generate_briefs.py --all")
        filters = scoped_filters(principal, {"region": region}, service)
        briefs = service.bundle.briefs_bundle.get("briefs", [])
        selected = [item for item in briefs if (not filters.get("region") or item["region"] == filters["region"])
                    and (not week_start or item["week_start"] == week_start)]
        total = len(selected)
        selected = selected[offset:offset + limit]
        items = [WeeklyBriefResponse(
            region=item["region"], week_start=item["week_start"], week_end=item.get("week_end"),
            stores_in_region=item["stores_in_region"],
            week_index=item.get("week_index"), is_quiet_week=item.get("is_quiet_week", False),
            summary=item.get("summary", {}), top_issues=item.get("top_issues", []),
            emerging_alerts_detail=item.get("emerging_alerts_detail", []),
            unresolved_store_context=item.get("unresolved_store_context", {}),
            precision_statement=item.get("precision_statement"),
            preview_url=f"/v1/weekly-briefs/{item['region']}/{item['week_start']}/preview",
            download_url=f"/v1/weekly-briefs/{item['region']}/{item['week_start']}/download",
        ) for item in selected]
        return WeeklyBriefPage(items=items, limit=limit, offset=offset, total=total,
                              next_offset=offset + len(items) if offset + len(items) < total else None)

    def brief_html(request: Request, region: str, week_start: str, principal: dict) -> str:
        validate_week_start(week_start)
        service = dashboard_data(request)
        scoped_filters(principal, {"region": region}, service)
        if not service.bundle.briefs_bundle:
            raise HTTPException(status_code=503, detail="Regional weekly brief artifact is unavailable")
        brief = service.brief(region, week_start)
        if brief is None:
            raise HTTPException(status_code=404, detail="No regional brief exists for that region and week")
        from briefs import render_brief_html
        return render_brief_html(brief)

    @app.get("/v1/weekly-briefs/{region}/{week_start}/preview", response_class=HTMLResponse, tags=["dashboard"])
    def preview_weekly_brief(region: str, week_start: str, request: Request,
                             principal: dict = Depends(get_current_principal)):
        return HTMLResponse(brief_html(request, region, week_start, principal))

    @app.get("/v1/weekly-briefs/{region}/{week_start}/download", response_class=HTMLResponse, tags=["dashboard"])
    def download_weekly_brief(region: str, week_start: str, request: Request,
                              principal: dict = Depends(get_current_principal)):
        safe_region = "".join(char.lower() if char.isalnum() else "_" for char in region).strip("_")
        return HTMLResponse(brief_html(request, region, week_start, principal), headers={
            "Content-Disposition": f'attachment; filename="{week_start}_{safe_region}_brief.html"',
        })

    @app.get("/v1/model-performance", response_model=ModelPerformanceResponse, tags=["dashboard"])
    def get_model_performance(request: Request, principal: dict = Depends(get_current_principal)):
        service = dashboard_data(request)
        return ModelPerformanceResponse(**service.model_performance())

    @app.get("/health/live", response_model=HealthLiveResponse, tags=["health"])
    async def health_live() -> HealthLiveResponse:
        """Process liveness; does not require model artifacts."""
        return HealthLiveResponse()

    @app.get(
        "/health/ready",
        response_model=HealthReadyResponse,
        responses={503: {"description": "Model engine or required files unavailable"}},
        tags=["health"],
    )
    async def health_ready(request: Request) -> HealthReadyResponse:
        """Readiness only when required artifacts and the prediction engine load."""
        current: EngineManager = request.app.state.engine_manager
        if not current.ready or request.app.state.feedback_store is None or request.app.state.auth_service is None:
            detail = current.startup_error or request.app.state.storage_error or "Required API services have not initialized"
            raise HTTPException(status_code=503, detail=detail)
        return HealthReadyResponse()

    @app.post(
        "/v1/feedback/preview",
        response_model=FeedbackPreviewResponse,
        responses={
            403: {"description": "Loopback requests only"},
            422: {"description": "Invalid feedback"},
            503: {"description": "Prediction engine unavailable"},
        },
        tags=["feedback-preview"],
    )
    def preview_feedback(
        payload: FeedbackCreateRequest,
        request: Request,
        principal: dict = Depends(get_current_principal),
    ) -> FeedbackPreviewResponse:
        """Classify one feedback item locally without storage or alert creation."""
        require_csrf(request, principal)
        current: EngineManager = request.app.state.engine_manager
        if not current.ready:
            raise HTTPException(status_code=503, detail=current.startup_error or "Prediction engine is unavailable")
        service = request.app.state.feedback_prediction_service
        if service is None:
            raise HTTPException(status_code=503, detail="Prediction service is unavailable")
        from .services import FeedbackInputError

        try:
            result = service.preview(payload)
            require_region_access(principal, service.region_for_store(result.store_id_resolved))
            return result
        except FeedbackInputError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    def require_engine_and_store(request: Request) -> None:
        current: EngineManager = request.app.state.engine_manager
        if not current.ready:
            raise HTTPException(status_code=503, detail=current.startup_error or "Prediction engine is unavailable")
        if request.app.state.feedback_store is None:
            raise HTTPException(status_code=503, detail=request.app.state.storage_error or "Application storage is unavailable")

    def request_fingerprint(payload: FeedbackCreateRequest) -> str:
        return hashlib.sha256(payload.model_dump_json().encode("utf-8")).hexdigest()

    def to_response(record: dict) -> FeedbackResponse:
        return FeedbackResponse(**record)

    def dashboard_data(request: Request):
        existing = request.app.state.dashboard_data_service
        if existing is not None:
            return existing
        try:
            from .services.dashboard_data import DashboardDataService

            service = DashboardDataService(active_settings.project_root, request.app.state.feedback_store)
            request.app.state.dashboard_data_service = service
            request.app.state.dashboard_data_error = None
            return service
        except Exception as exc:
            request.app.state.dashboard_data_error = f"Historical dashboard data unavailable ({type(exc).__name__})"
            LOGGER.exception("Dashboard data initialization failed")
            raise HTTPException(status_code=503, detail="Historical dashboard data is unavailable") from exc

    def validate_week_start(value: str | None) -> None:
        if value is None:
            return
        from datetime import date

        try:
            parsed = date.fromisoformat(value)
            if parsed.weekday() != 0:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="week_start must be a Monday date in YYYY-MM-DD format") from exc

    def scoped_filters(principal: dict, filters: dict, service) -> dict:
        scoped = dict(filters)
        if principal["role"] == "regional_manager":
            assigned_region = principal["assigned_region"]
            if scoped.get("region") and scoped["region"] != assigned_region:
                raise HTTPException(status_code=403, detail="Requested region is outside the user's assigned region")
            scoped["region"] = assigned_region
            if scoped.get("store_id") and scoped["store_id"] != "Unresolved / Chain-Wide":
                region = service.store_regions.get(scoped["store_id"].strip().upper())
                if region != assigned_region:
                    raise HTTPException(status_code=403, detail="Selected store is outside the user's assigned region or unresolved")
            elif scoped.get("store_id") == "Unresolved / Chain-Wide":
                raise HTTPException(status_code=403, detail="Unresolved records are not assigned to a regional manager")
        return scoped

    @app.post("/v1/feedback", response_model=FeedbackResponse, status_code=201, tags=["feedback"])
    def create_feedback(
        payload: FeedbackCreateRequest,
        request: Request,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
        principal: dict = Depends(get_current_principal),
    ):
        """Classify and persist a new live record without changing historical files."""
        require_csrf(request, principal)
        require_engine_and_store(request)
        store = request.app.state.feedback_store
        fingerprint = request_fingerprint(payload)
        try:
            if idempotency_key:
                prior = store.get_idempotent(idempotency_key, fingerprint)
                if prior is not None:
                    return to_response(prior)
            prediction = request.app.state.feedback_prediction_service.predict_record(payload)
            require_region_access(principal, prediction.get("region"))
            saved, _created = store.insert(prediction, idempotency_key, fingerprint)
            return to_response(saved)
        except FeedbackInputError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/v1/feedback/{feedback_id}", response_model=FeedbackResponse, tags=["feedback"])
    def get_feedback(feedback_id: str, request: Request, principal: dict = Depends(get_current_principal)):
        service = dashboard_data(request)
        records = service.records("all")
        matches = records[records["feedback_id"].astype(str).eq(feedback_id)]
        if matches.empty:
            raise HTTPException(status_code=404, detail="Feedback record not found")
        row = matches.iloc[0]
        region_value = row.get("region")
        if not can_access_region(principal, str(region_value) if isinstance(region_value, str) and region_value else None):
            # Match the not-found response so an ID probe cannot reveal cross-region record existence.
            raise HTTPException(status_code=404, detail="Feedback record not found")
        return FeedbackResponse(**service.feedback_payload(row))

    @app.get("/v1/feedback", response_model=FeedbackPage, tags=["feedback"])
    def list_feedback(
        request: Request,
        region: str | None = None,
        week_start: str | None = None,
        store_id: str | None = None,
        severity: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
        actionable: bool | None = None,
        channel: str | None = None,
        search: str | None = Query(default=None, max_length=200),
        source: str = Query(default="live", pattern="^(live|historical|all)$"),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        principal: dict = Depends(get_current_principal),
    ):
        service = dashboard_data(request)
        if week_start:
            try:
                from datetime import date
                parsed = date.fromisoformat(week_start)
                if parsed.weekday() != 0:
                    raise ValueError
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="week_start must be a Monday date in YYYY-MM-DD format") from exc
        if principal["role"] == "regional_manager":
            assigned_region = principal["assigned_region"]
            if region is not None and region != assigned_region:
                raise HTTPException(status_code=403, detail="Requested region is outside the user's assigned region")
            region = assigned_region
            if store_id is not None:
                selected_region = request.app.state.feedback_prediction_service.region_for_store(store_id)
                if selected_region != assigned_region:
                    raise HTTPException(status_code=403, detail="Selected store is outside the user's assigned region or unresolved")
        filters = scoped_filters(principal, {"region": region, "week_start": week_start, "store_id": store_id,
                                             "severity": severity, "actionable": actionable,
                                             "channel": channel, "search": search}, service)
        frame = service.filtered_records(source, filters)
        frame = frame.sort_values(["created_at_dt", "feedback_id"], ascending=[False, True], kind="mergesort")
        total = int(frame["feedback_id"].nunique())
        page = frame.iloc[offset:offset + limit]
        items = [FeedbackResponse(**service.feedback_payload(row)) for _, row in page.iterrows()]
        next_offset = offset + len(items) if offset + len(items) < total else None
        return FeedbackPage(items=items, limit=limit, offset=offset, total=total, next_offset=next_offset)

    @app.post("/v1/feedback/upload", response_model=FeedbackUploadResult, tags=["feedback"])
    async def upload_feedback(
        request: Request,
        file: UploadFile = File(...),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=160),
        principal: dict = Depends(get_current_principal),
    ):
        require_csrf(request, principal)
        require_engine_and_store(request)
        if file.content_type not in {"text/csv", "application/vnd.ms-excel", "application/csv"}:
            raise HTTPException(status_code=422, detail="Upload must be a CSV file")
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="CSV upload exceeds the 1 MiB limit")
        try:
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
            headers = set(reader.fieldnames or [])
            if "text" not in headers:
                raise ValueError("CSV must include a text column")
            unexpected = headers - {"text", "channel", "rating", "store_id", "created_at"}
            if unexpected:
                raise ValueError("Unsupported CSV columns: " + ", ".join(sorted(unexpected)))
            rows = list(reader)
        except (UnicodeDecodeError, csv.Error, ValueError) as exc:
            raise HTTPException(status_code=422, detail=f"Invalid CSV: {exc}") from exc
        if len(rows) > MAX_UPLOAD_ROWS:
            raise HTTPException(status_code=413, detail=f"CSV upload exceeds the {MAX_UPLOAD_ROWS}-row limit")
        accepted: list[FeedbackPredictionResponse] = []
        errors: list[dict[str, str | int]] = []
        store = request.app.state.feedback_store
        predictor = request.app.state.feedback_prediction_service
        for row_number, row in enumerate(rows, start=2):
            try:
                values: dict = {key: row.get(key) or None for key in ("text", "channel", "rating", "store_id", "created_at")}
                if values.get("rating") is not None:
                    values["rating"] = int(values["rating"])
                if values.get("created_at") is not None:
                    from datetime import datetime
                    values["created_at"] = datetime.fromisoformat(values["created_at"].replace("Z", "+00:00"))
                payload = FeedbackCreateRequest(**values)
                fingerprint = request_fingerprint(payload)
                row_key = f"{idempotency_key}:row:{row_number}" if idempotency_key else None
                if row_key:
                    prior = store.get_idempotent(row_key, fingerprint)
                    if prior is not None:
                        accepted.append(FeedbackPredictionResponse(**{k: prior[k] for k in FeedbackPredictionResponse.model_fields}))
                        continue
                prediction = await run_in_threadpool(predictor.predict_record, payload)
                if not can_access_region(principal, prediction.get("region")):
                    errors.append({"row": row_number, "error": "Feedback is outside the user's assigned region or unresolved"})
                    continue
                saved, _created = await run_in_threadpool(store.insert, prediction, row_key, fingerprint)
                accepted.append(FeedbackPredictionResponse(**{k: saved[k] for k in FeedbackPredictionResponse.model_fields}))
            except (ValueError, FeedbackInputError, IdempotencyConflict) as exc:
                errors.append({"row": row_number, "error": str(exc)})
        return FeedbackUploadResult(accepted=len(accepted), rejected=len(errors), items=accepted, errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {
            401: "unauthenticated",
            403: "forbidden",
            404: "not_found",
            409: "idempotency_conflict",
            422: "validation_error",
            413: "upload_too_large",
            429: "rate_limited",
            501: "not_implemented",
            503: "engine_not_ready",
        }.get(exc.status_code, "http_error")
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content={"error": {
                "code": code,
                "message": str(exc.detail),
                "details": None,
                "request_id": getattr(request.state, "request_id", "unknown"),
            }},
        )

    return app


app = create_app()
