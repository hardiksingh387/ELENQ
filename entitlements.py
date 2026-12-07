"""Server-side entitlement and OAuth integration seams; no pretend billing/OAuth."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Entitlement:
    requests_per_day: int
    calls_per_day: int
    shared_providers: bool = True
    byok: bool = True

class EntitlementProvider:
    def for_user(self, user):
        raise NotImplementedError

class LocalEntitlements(EntitlementProvider):
    def for_user(self, user):
        plans = {"guest": Entitlement(20, 120, True, False),
                 "free": Entitlement(50, 400), "pro": Entitlement(500, 4000),
                 "team": Entitlement(2000, 16000)}
        return plans.get(user["plan"], plans["free"])

class OAuthProviderAdapter:
    """Implement PKCE/state/callback and encrypted refresh storage for each service.
    API-key connections work today. OAuth is explicitly unavailable until configured.
    """
    def authorization_url(self, *, state, redirect_uri, code_challenge):
        raise NotImplementedError("OAuth has not been configured for this provider.")
    def exchange_code(self, *, code, redirect_uri, code_verifier):
        raise NotImplementedError("OAuth has not been configured for this provider.")
