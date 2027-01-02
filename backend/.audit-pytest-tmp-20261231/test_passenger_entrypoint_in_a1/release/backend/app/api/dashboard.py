"""Authenticated administrator overview and account identity."""

from apiflask import APIBlueprint, abort

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.models.identity import Account
from app.schemas.dashboard import AdminIdentity, DashboardQuery, DashboardSummary
from app.services.dashboard import summary


dashboard_bp = APIBlueprint("dashboard_admin", __name__, tag="Admin dashboard")


@dashboard_bp.before_request
@dashboard_bp.auth_required(bearer_auth, roles=["admin"])
def require_admin():
    pass


@dashboard_bp.after_request
def no_dashboard_cache(response):
    response.cache_control.no_store = True
    return response


@dashboard_bp.get("/admin/dashboard/me")
@dashboard_bp.output(AdminIdentity)
def admin_identity():
    account = get_session().get(Account, bearer_auth.current_user.account_id)
    if account is None:
        abort(401, "Authentication required")
    return AdminIdentity(email=account.email, username=account.username)


@dashboard_bp.get("/admin/dashboard/summary")
@dashboard_bp.input(DashboardQuery, location="query")
@dashboard_bp.output(DashboardSummary)
def dashboard_summary(query_data: DashboardQuery):
    return summary(get_session(), query_data.days)
