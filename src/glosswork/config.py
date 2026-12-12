"""Environment-driven configuration (PRD FR-P3, docs/DATA_MODEL.md section 13)."""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import AwareDatetime, Field, TypeAdapter, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: The port the container's server listens on (``entrypoint.py``). Named so startup work
#: that must wait for the bind can probe it (change 66).
LISTEN_PORT = 8000


class ConfigError(Exception):
    """Raised when environment configuration is invalid. Message names the offending variable."""


# The length floor on ``GW_BOOTSTRAP_SECRET`` (DD-18: every bound is a setting or a
# named constant). A floor, not an entropy check -- 32 identical characters pass it. A
# random secret of this length cannot be guessed online, which is also why the claim
# route carries no rate limiter: the login limiter's per-source window is shared with
# human sign-in, so failed claims would spend the budget of every person behind the
# same address.
BOOTSTRAP_SECRET_MIN_LENGTH = 32

# The length floor on ``GW_OPERATOR_TOKEN`` (DD-39), beside its sibling above and
# for the same reason: a floor, not an entropy check. It guards a read rather than a
# one-time claim, so the value is presented on every poll for the life of the
# deployment, which is the argument for a floor rather than against one.
OPERATOR_TOKEN_MIN_LENGTH = 32

# The length floor on ``GW_RELAY_TOKEN`` (change 9), beside its two siblings above and for
# their reason: a floor, not an entropy check. The token alone identifies this workspace to
# the hosting control plane's relay, so the control plane generates it at least this long,
# and a shorter one refuses startup rather than a first sign-in.
RELAY_TOKEN_MIN_LENGTH = 32

# Hosts a relay URL may name over plain ``http``: loopback only, for tests and local
# development. Anything else must be ``https``, because the relay token rides every
# request in the ``Authorization`` header.
RELAY_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

# The three variables that turn on the workspace's own TLS (DD-46), in the order a refusal
# names them. They are the only names allowed under ``GW_TLS_``: see ``_check_tls``.
TLS_VARIABLE_PREFIX = "GW_TLS_"
TLS_VARIABLES = ("GW_TLS_CERT_FILE", "GW_TLS_KEY_FILE", "GW_TLS_CLIENT_CA_FILE")

# The one sentence every refusal of ``GW_TRIAL_ENDS_AT`` carries, whichever rule refused
# it. pydantic's own wording for a time with no offset gives no example, so it never
# reaches the operator for this variable.
TRIAL_ENDS_AT_REFUSAL = (
    "must be an ISO 8601 date and time with a UTC offset or Z, such as 2026-10-09T15:00:00Z"
)

_AWARE_DATETIME = TypeAdapter(AwareDatetime)


def _is_a_number(value: str) -> bool:
    """Whether Python's ``float()`` accepts ``value``."""
    try:
        float(value)
    except ValueError:
        return False
    return True


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GW_", extra="ignore")

    data_dir: Path = Field(default=Path("/data"))
    auth_mode: Literal["standalone", "oidc", "both"] = "standalone"
    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None
    oidc_admin_groups: str | None = None
    # Groups mapped to the `creator` role. Shaped exactly like
    # `oidc_admin_groups` because it is the same idea one role down: without it the
    # provider can only ever say `admin` or `member`, so a `creator` set out of band is
    # overwritten at the principal's next login. Unset means nobody, which is why a
    # deployment that never sets it behaves exactly as if the variable did not exist.
    oidc_creator_groups: str | None = None
    # The ID-token claim carrying group membership (FR-I2). Configurable because
    # providers differ; Okta's default is "groups". Both group variables are matched
    # against this one claim.
    oidc_group_claim: str = "groups"
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
    # The shared secret that enables ``POST /api/v1/bootstrap`` (DD-37), where a
    # program that started this container exchanges it for the first administrator's
    # credential, exactly once.
    #
    # Unset by default, and **blank counts as unset**: ``.env.example`` ships every
    # variable with an empty value, and an operator running the image with that file as
    # ``--env-file`` would otherwise have a deployment that refuses to start over a
    # feature they never asked for. A deployment that does not set this behaves exactly
    # as if the feature did not exist (hosted-only behaviour is configuration of the one
    # image, never a fork).
    bootstrap_secret: str | None = None
    # The credential that opens ``GET /api/v1/usage`` (DD-39, FR-P10), where the
    # operator running this image for somebody else reads how much of it is being used.
    #
    # It is **not** a tenant credential and cannot be made into one: it is not a row in
    # ``access_tokens``, so a workspace administrator cannot mint it, list it, revoke it
    # or restore it from a backup. That is the whole of what "an operator token separate
    # from tenant PATs" means, and it is why this is a setting rather than a fourth value
    # in that table's ``scope`` CHECK constraint -- which would be an edit to the access
    # model, and a hosting feature does not change the access model.
    #
    # Unset by default, and **blank counts as unset**, exactly as ``GW_BOOTSTRAP_SECRET``
    # and ``GW_SUBSCRIBE_URL`` are: ``.env.example`` ships every variable empty, and an
    # operator running the image with that file as ``--env-file`` would otherwise have a
    # deployment that refuses to start over a feature they never asked for. Unlike those
    # two, this one's blank-is-off is pinned by a test, in
    # ``tests/test_operator_usage.py``.
    #
    # Rotation is a restart. For a hosted machine that is seconds; for self-host it is a
    # ``docker run`` flag, and self-host sets it not at all.
    operator_token: str | None = None
    # Whether ``GW_OPERATOR_TOKEN`` may also take a backup, at
    # ``POST /api/v1/operator/backup`` (DD-39). Off by default, and that is the point: a
    # deployment that set the token when it opened only the usage counts keeps exactly
    # that through an upgrade, and the credential's reach grows only where somebody
    # turned this on. Turning it on hands the holder of the token a full copy of the
    # workspace: every record, attachment and audit row, and its password hashes.
    #
    # A boolean like ``read_only`` below, so a **blank value refuses startup** naming the
    # variable and never reads as on, and ``.env.example`` ships it as ``false``. Two more
    # refusals live in ``load_settings``: on with no token, and on with a token equal to
    # ``GW_RELAY_TOKEN``. ``UsageService.require_operator_backup`` is its only reader.
    operator_backup: bool = False
    embedding_model: str = "bge-small-en-v1.5"
    embedding_enabled: bool = True
    # Where the image baked the embedding model (DD-32). The model is never
    # fetched at runtime: this names a directory that already exists in the image, and
    # startup fails fast citing this variable when the files are missing while
    # embedding is enabled. In a source checkout it points at <repo>/models, which
    # `uv run python scripts/fetch_model.py` populates.
    model_dir: Path = Field(default=Path("/app/models"))
    max_attachment_bytes: int = 26_214_400
    # Request-body ceilings (DD-18). Every input is bounded and a bad one is a 4xx.
    #
    # ``max_request_bytes`` is the edge cap on ``/api/`` bodies, and 4 MiB is chosen to
    # **agree with a cap that is already live** rather than to match a number in a
    # library's documentation: ``streamable_http_app`` takes the SDK's
    # ``DEFAULT_MAX_REQUEST_BODY_SIZE`` of 4 MiB, so the MCP surface is body-capped
    # whatever REST does. One setting governs both, which is what keeps the two from
    # drifting and what lets a 413 carry the same envelope on either.
    #
    # Two routes legitimately take more and enforce their own ceiling: the attachment
    # upload (``max_attachment_bytes``) and the CSV import (``max_csv_import_bytes``).
    # Neither in-app cap bounds the bytes that reach the container's temp directory
    # before the route's bounded read runs -- Starlette spools a multipart upload first --
    # so the proxy's ``client_max_body_size`` is the control there and
    # docs/DEPLOYMENT.md section 4 says so.
    max_request_bytes: int = 4_194_304
    # The attachment cap's number, for the attachment cap's reason: a CSV import is one
    # transaction against the single writer, and a file this size is already far past
    # anything the perf work imported.
    max_csv_import_bytes: int = 26_214_400
    # Above anything the perf work imported and below where the single writer is pinned
    # for minutes. Refused before any row is parsed, so an over-sized batch costs nothing.
    max_csv_import_rows: int = 20_000
    # Export streams, so this bounds *work* rather than memory. The default is the
    # number export once enforced as a silent truncation, so no export that used to
    # succeed is refused by it; over the ceiling is a refusal naming the cap, never a
    # quietly shortened file.
    max_csv_export_rows: int = 100_000
    base_url: str | None = None
    # The workspace's display name, shown at the top of the sidebar (DD-28). Unset
    # means the sidebar renders the mark alone, not a fallback to the product name --
    # docs/DESIGN.md 4.3 says in terms that the product name does not appear in the
    # shell, so inventing one to fill the space would contradict the point of the
    # setting.
    workspace_name: str | None = None
    # How long an upload ticket lives, in seconds (DD-16).
    #
    # A ticket is a credential that lands in a model's context and therefore in
    # transcripts and logs, which is inherent to any design where the agent runs the
    # HTTP request itself; the mitigation is blast radius, and this is the largest part
    # of it. Five minutes is long enough for a model to read a local file and issue one
    # POST, and short enough that a ticket recovered from a log later is already dead.
    # Lengthening it widens exactly that window and nothing else.
    upload_ticket_ttl_seconds: int = 300
    # Change 61. On, the workspace is its own OAuth authorization server for ``/mcp``, so
    # Claude and ChatGPT connect each person by sign-in. Off (the default), none of its
    # routes exists and ``/mcp`` answers exactly as before. Hosted workspaces have it on;
    # on self-host it is the operator's choice (Q93), and it needs the workspace reachable
    # over public HTTPS. Requires ``GW_BASE_URL`` (``_check_oauth``).
    oauth_enabled: bool = False
    # How long an access token issued by sign-in lives. An hour, so a disconnect or a
    # deactivation that some path missed still ends within the hour; the app refreshes.
    oauth_access_token_seconds: int = 3600
    # How long a refresh token lives from its own issue. Each refresh issues a new one, so
    # a connection in use never lapses; one unused this long asks the person to connect
    # again.
    oauth_refresh_token_days: int = 30
    log_level: Literal["debug", "info", "warning", "error", "critical"] = "info"
    # Argon2id cost parameters (FR-I1). Exposed because the memory cost is a real
    # working-set consideration in a memory-capped container: each concurrent hash holds
    # ``argon2_memory_kib`` KiB. Library defaults (t=3, m=65536 KiB, p=4) are the floor
    # this deployment ships with, not a value anyone should lower without cause.
    argon2_time_cost: int = 3
    argon2_memory_kib: int = 65536
    argon2_parallelism: int = 4
    # Minimum local-account password length. A length floor only: no composition
    # rules, no regex. Short passwords are rejected with ``validation_failed``.
    password_min_length: int = 12
    # Session cookie attributes and lifetime (DD-9, DD-10).
    #
    # ``Secure`` is configuration, not an inference from the inbound request's scheme:
    # ``uvicorn.run`` sets ``proxy_headers=True`` but leaves ``forwarded_allow_ips`` at
    # its ``127.0.0.1`` default, so behind the TLS-terminating proxy FR-P7 assumes,
    # ``X-Forwarded-Proto`` is discarded from a non-loopback proxy and the scheme reads
    # ``http`` — a cookie inferred from that would ship without ``Secure`` in production
    # with nothing failing. Defaulting to ``true`` makes the safe value the one a
    # deployment gets by not thinking about it; a developer serving plain HTTP on
    # localhost sets this to ``false`` deliberately, the same fail-closed convention as
    # the ``GW_INSECURE_*`` variables it replaces.
    cookie_secure: bool = True
    # Absolute and idle session lifetimes, both enforced server-side at resolution; the
    # cookie itself carries no ``Max-Age``.
    session_lifetime_hours: int = 12
    session_idle_hours: int = 8
    # Login rate limiting (FR-I1; DD-9).
    #
    # Argon2id's ~33 ms per verification caps a single core near 30 guesses/second,
    # which is a speed bump and not a limit, and the bootstrap administrator is a
    # local password account and the highest-value credential in the deployment. The
    # window is fixed and there are two of them -- one keyed on the (lowercased email,
    # source IP) pair and one on the source alone; see ``services/rate_limit.py`` for
    # why the pair is not enough on its own and why the source window is a second
    # dictionary rather than a sentinel key.
    login_max_attempts: int = 10
    # A second, per-source budget over the same window (DD-14). Six times the
    # per-account one: generous enough for an office behind a correctly configured
    # proxy, and it caps a single address at 12 Argon2id verifications a minute instead
    # of unlimited. A deployment behind an *untrusted* proxy sees every attempt as
    # coming from the proxy and shares one budget, which is why the default is generous
    # and why `GW_TRUSTED_PROXY_IPS` matters (docs/DEPLOYMENT.md section 4).
    login_ip_max_attempts: int = 60
    login_window_seconds: int = 300
    # Extra ``Host`` header values the MCP transport accepts, beyond the one implied
    # by ``GW_BASE_URL`` (FR-P7). Comma-separated; ``host:*`` matches any port on
    # that host. See ``mcp_allowed_hosts`` below for why an empty allowlist leaves the
    # check off rather than rejecting everything.
    mcp_allowed_hosts: str = ""
    # Proxy addresses uvicorn trusts to set ``X-Forwarded-Proto``/``X-Forwarded-For``
    # (FR-P7). Passed to ``uvicorn.run`` as ``forwarded_allow_ips`` from
    # ``entrypoint.py``; the default trusts only loopback, matching uvicorn's own
    # default and requiring an operator to name their real proxy explicitly.
    trusted_proxy_ips: str = "127.0.0.1"
    # Read-only mode (DD-38). When true, every REST and MCP write is refused with 409
    # ``workspace_read_only`` except the six calls ``scopes.READ_ONLY_OPEN_ROUTES`` names,
    # and reads and full export keep working. A hosted workspace is frozen this way when
    # its trial ends; a self-hosted operator uses it for a migration window or a deployment
    # kept for reference. Read once at startup, so changing it is a restart.
    #
    # A boolean like every other boolean here, so a **blank value refuses startup** naming
    # the variable, and ``.env.example`` ships it as ``false`` rather than blank.
    read_only: bool = False
    # Where a refused write tells its caller to subscribe. Optional, and **blank counts as
    # unset**, as ``GW_BOOTSTRAP_SECRET`` does, because ``.env.example`` ships it blank.
    # Independent of ``GW_READ_ONLY``: self-host has no subscribe page, and a trial banner
    # needs the link while the trial is still running.
    subscribe_url: str | None = None
    # When a hosted trial ends (change 30). Optional, and **blank counts as unset**, as
    # ``GW_SUBSCRIBE_URL`` does. With it set, the workspace document reports it beside the
    # subscribe address and the web UI counts down to it; with it unset, as on every
    # self-hosted workspace, there is no banner and nothing else changes. The workspace
    # stores nothing and enforces nothing for it: the freeze is ``GW_READ_ONLY`` above, set
    # independently. Read once at startup, so changing it is a restart.
    #
    # Held as a UTC time: the validator below converts it once, so nothing on the request
    # path can fail on its value. A time already in the past is legal, because a frozen
    # workspace is restarted with it still set.
    trial_ends_at: datetime | None = None
    # Email-code sign-in (change 9). The workspace never sends email itself: it asks the
    # hosting control plane's relay to, with a request naming one of two templates and
    # typed fields (docs/DEPLOYMENT.md section 5a). Codes are on exactly when both are set,
    # and **blank counts as unset**, as ``GW_BOOTSTRAP_SECRET`` does, because
    # ``.env.example`` ships every variable blank. There is no SMTP option and no other
    # sender, deliberately and for good: a self-hosted workspace keeps passwords or its own
    # OIDC provider, and a workspace without these behaves exactly as before.
    relay_url: str | None = None
    relay_token: str | None = None
    # The workspace's own TLS, locked to one client certificate (DD-46). With all three
    # set, the entry point hands uvicorn the certificate, the key, the client CA and
    # ``CERT_REQUIRED`` together, and a caller without a certificate chaining to that CA
    # fails the TLS handshake before any request is read. With none, the process serves
    # plain HTTP behind the operator's own proxy, as it always has.
    #
    # All three or none, and ``load_settings`` refuses anything between, because the half
    # states are silently open when handed to uvicorn as they are: the CA alone serves
    # plain HTTP to anyone, and the certificate and key alone serve TLS to anyone. There is
    # no setting for TLS without the client certificate check.
    #
    # **Blank counts as unset**, because ``.env.example`` ships the three blank. That
    # takes its own validator, below: a ``Path`` field given a blank value parses to the
    # current directory, which reads as set.
    tls_cert_file: Path | None = None
    tls_key_file: Path | None = None
    tls_client_ca_file: Path | None = None

    @field_validator("tls_cert_file", "tls_key_file", "tls_client_ca_file", mode="before")
    @classmethod
    def _blank_path_is_unset(cls, value: object) -> object:
        """Before parsing, unlike ``_blank_is_unset`` below: by the time a ``Path`` field
        has been parsed, a blank value is already ``Path(".")``."""
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value

    @property
    def tls_enabled(self) -> bool:
        """Whether this process terminates TLS itself and requires a client certificate
        (DD-46). The only thing the entry point reads to decide."""
        return (
            self.tls_cert_file is not None
            and self.tls_key_file is not None
            and self.tls_client_ca_file is not None
        )

    @field_validator("relay_url", "relay_token")
    @classmethod
    def _blank_is_unset(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value

    @property
    def email_codes_enabled(self) -> bool:
        """Whether this workspace signs people in by emailed code (change 9)."""
        return self.relay_url is not None and self.relay_token is not None

    @field_validator("subscribe_url")
    @classmethod
    def _absolute_http_subscribe_url(cls, value: str | None) -> str | None:
        """Blank is unset; anything else must be an absolute ``http`` or ``https`` URL.

        An agent is told to go to this address, so a relative path, another scheme, or a
        missing host is an address nobody can act on. Refused here rather than at the
        first refused write, because that is a diagnosis nobody at the write can act on.
        """
        if value is None or not value.strip():
            return None
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(
                "must be an absolute http or https URL, such as https://example.com/subscribe"
            )
        return value

    @field_validator("trial_ends_at", mode="before")
    @classmethod
    def _utc_trial_end(cls, value: object) -> object:
        """Blank is unset; anything else must be a date and time with an offset, and is
        held as its UTC equal. Every refusal is ``TRIAL_ENDS_AT_REFUSAL``.

        Before parsing, because the datetime type alone is wrong in both directions. It
        refuses a trailing space or newline, so the value is trimmed first. And it reads
        ``1790000000``, ``1790000000.5`` and ``-1`` as seconds since 1970, so anything
        ``float()`` accepts is refused before the type sees it: a mistyped number that
        silently became a trial end could not be diagnosed from a banner.

        The conversion to UTC happens here, once, because it can fail:
        ``9999-12-31T23:59:59-14:00`` parses, and is past the end of the calendar in UTC.
        Left to the request, that value starts a workspace whose workspace document and
        operator usage read both answer 500.
        """
        if value is None:
            return None
        if isinstance(value, datetime):
            text = value.isoformat()
        elif isinstance(value, str):
            text = value.strip()
        else:
            raise ValueError(TRIAL_ENDS_AT_REFUSAL)
        if not text:
            return None
        if _is_a_number(text):
            raise ValueError(TRIAL_ENDS_AT_REFUSAL)
        try:
            return _AWARE_DATETIME.validate_python(text).astimezone(UTC)
        except (ValidationError, OverflowError, ValueError):
            raise ValueError(TRIAL_ENDS_AT_REFUSAL) from None

    @field_validator("max_attachment_bytes")
    @classmethod
    def _positive_attachment_bytes(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("must be a positive integer")
        return value

    @field_validator(
        "max_request_bytes",
        "upload_ticket_ttl_seconds",
        "oauth_access_token_seconds",
        "oauth_refresh_token_days",
        "max_csv_import_bytes",
        "max_csv_import_rows",
        "max_csv_export_rows",
        "argon2_time_cost",
        "argon2_memory_kib",
        "argon2_parallelism",
        "password_min_length",
        "session_lifetime_hours",
        "session_idle_hours",
        "login_max_attempts",
        "login_ip_max_attempts",
        "login_window_seconds",
    )
    @classmethod
    def _positive_int(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("must be a positive integer")
        return value

    def mcp_allowed_host_values(self) -> list[str]:
        """The ``Host`` values the MCP transport accepts (FR-P7).

        Composed of the host implied by ``GW_BASE_URL`` and whatever
        ``GW_MCP_ALLOWED_HOSTS`` adds, deduplicated and order-preserving.

        **An empty result means the check stays off**, and that is a decision rather
        than an oversight. The SDK's validator is an exact-match allowlist, so
        enabling it with nothing in it rejects every MCP request; a deployment that
        never set ``GW_BASE_URL`` (which is optional outside OIDC mode) would lose its
        agent surface entirely at upgrade, for a control that is defense in depth
        here. DD-8 already puts MCP authorization on the bearer token, not the
        ``Host`` header. So: configure a base URL or an allowlist and the check turns
        itself on; configure neither and it stays off. ``app.py`` logs
        which of the two is in force at startup, so the state is observable rather
        than silent.
        """
        values: list[str] = []
        if self.base_url:
            netloc = urlparse(self.base_url).netloc
            if netloc:
                values.append(netloc)
        values.extend(part.strip() for part in self.mcp_allowed_hosts.split(",") if part.strip())
        return list(dict.fromkeys(values))

    def mcp_allowed_origin_values(self) -> list[str]:
        """The ``Origin`` values the MCP transport accepts (DD-15).

        Derived from the same two sources :meth:`mcp_allowed_host_values` composes, so
        enabling one allowlist cannot disable the other. Left unpopulated, the SDK
        defaults it to ``[]``, which -- once ``GW_BASE_URL`` is set and the check turns
        itself on -- refuses a request carrying the deployment's **own** ``Origin`` with
        403 "Invalid Origin header". A same-origin
        browser client was the one caller the hardening was certain to break.

        The two sources know different things, so the scheme is derived rather than
        assumed:

        - ``GW_BASE_URL`` carries a scheme, and it is used. Assuming ``https://`` here
          would refuse the deployment's own ``Origin`` on any internal host served over
          plain HTTP, which is the same bug under a new name.
        - a ``GW_MCP_ALLOWED_HOSTS`` entry carries none, so it yields **both** forms.
        - a ``:*`` port wildcard is preserved, because ``_validate_origin`` supports the
          same suffix as ``_validate_host``: ``dt.internal:*`` becomes
          ``https://dt.internal:*``.

        An absent ``Origin`` is valid to the SDK regardless (``_validate_origin``
        returns ``True`` on a falsy value), so this cannot break a non-browser client.
        An empty result leaves the check off for the same reason the host list does.
        """
        values: list[str] = []
        if self.base_url:
            parsed = urlparse(self.base_url)
            if parsed.netloc and parsed.scheme:
                values.append(f"{parsed.scheme}://{parsed.netloc}")
        for part in self.mcp_allowed_hosts.split(","):
            host = part.strip()
            if host:
                values.append(f"https://{host}")
                values.append(f"http://{host}")
        return list(dict.fromkeys(values))

    def admin_groups(self) -> frozenset[str]:
        """``GW_OIDC_ADMIN_GROUPS`` parsed into a set (FR-I2). Comma-separated, blank
        entries dropped, so an empty or unset value maps every identity to ``member``."""
        return _parse_groups(self.oidc_admin_groups)

    def creator_groups(self) -> frozenset[str]:
        """``GW_OIDC_CREATOR_GROUPS`` parsed into a set (FR-I2). Same shape and same
        fail-safe as :meth:`admin_groups`: unset maps nobody to ``creator``, so adding the
        variable is what turns the mapping on and removing it turns it off."""
        return _parse_groups(self.oidc_creator_groups)


def _parse_groups(raw: str | None) -> frozenset[str]:
    """One parser for both group variables, so they cannot drift in how they treat
    whitespace, blanks, or an unset value."""
    return frozenset(part.strip() for part in (raw or "").split(",") if part.strip())


def _format_pydantic_error(exc: ValidationError) -> str:
    lines = []
    for error in exc.errors():
        field = error["loc"][0] if error["loc"] else "unknown"
        env_var = f"GW_{str(field).upper()}"
        lines.append(f"  {env_var}: {error['msg']}")
    return "\n".join(lines)


def load_settings() -> Settings:
    """Load and validate settings from the environment, failing fast on error.

    Raises ConfigError naming the offending GW_* variable(s) rather than letting a raw
    pydantic ValidationError (which reports field names, not env var names) escape.
    """
    try:
        settings = Settings()
    except ValidationError as exc:
        raise ConfigError("Invalid configuration:\n" + _format_pydantic_error(exc)) from exc

    if settings.auth_mode in ("oidc", "both"):
        if not settings.oidc_issuer:
            raise ConfigError("GW_OIDC_ISSUER: required when GW_AUTH_MODE is 'oidc' or 'both'")
        if not settings.oidc_client_id:
            raise ConfigError("GW_OIDC_CLIENT_ID: required when GW_AUTH_MODE is 'oidc' or 'both'")
        if not settings.base_url:
            # The OIDC redirect_uri is built from this, never from the inbound request
            # (FR-P7): deriving it from the request would reintroduce the same
            # proxy-scheme trust problem GW_COOKIE_SECURE's default exists to avoid.
            raise ConfigError("GW_BASE_URL: required when GW_AUTH_MODE is 'oidc' or 'both'")

    if settings.bootstrap_secret:
        # Every refusal here names the variable to fix and none of them echoes the
        # secret. They are startup errors rather than a refusal at
        # claim time because the caller of a claim is a program that has already
        # provisioned a container: telling it "409" on the one call it makes, for a
        # reason set at boot, is a diagnosis nobody can act on from there.
        if not settings.base_url:
            raise ConfigError(
                "GW_BASE_URL: required when GW_BOOTSTRAP_SECRET is set. The bootstrap "
                "handoff returns absolute mcp_url and sign_in_url values, which cannot "
                "be composed without it."
            )
        if len(settings.bootstrap_secret) < BOOTSTRAP_SECRET_MIN_LENGTH:
            raise ConfigError(
                f"GW_BOOTSTRAP_SECRET: must be at least {BOOTSTRAP_SECRET_MIN_LENGTH} "
                "characters. Generate one with 'openssl rand -base64 32'."
            )
        if settings.auth_mode == "oidc":
            raise ConfigError(
                "GW_AUTH_MODE: cannot be 'oidc' when GW_BOOTSTRAP_SECRET is set. In "
                "'oidc' mode local password sign-in is refused, so the administrator "
                "the claim creates could never sign in at the sign_in_url it returns. "
                "Use 'standalone' or 'both'."
            )
        for name, value in (
            ("GW_BOOTSTRAP_ADMIN_EMAIL", settings.bootstrap_admin_email),
            ("GW_BOOTSTRAP_ADMIN_PASSWORD", settings.bootstrap_admin_password),
        ):
            if value:
                raise ConfigError(
                    f"{name}: cannot be set when GW_BOOTSTRAP_SECRET is set. The "
                    "environment bootstrap creates the administrator at startup, which "
                    "would leave every claim refused as already bootstrapped. Choose "
                    "one bootstrap path."
                )

    if settings.operator_token and len(settings.operator_token) < OPERATOR_TOKEN_MIN_LENGTH:
        # A startup refusal rather than a refusal at read time, for the same reason the
        # bootstrap checks above are: the caller of a usage read is a hosting operator
        # polling on a schedule, and telling it "401" for a reason set at boot is a
        # diagnosis nobody can act on from there. The message names the variable and
        # never echoes the value.
        raise ConfigError(
            f"GW_OPERATOR_TOKEN: must be at least {OPERATOR_TOKEN_MIN_LENGTH} characters. "
            "Generate one with 'openssl rand -base64 32'. Leave it unset, or blank, to "
            "keep the usage endpoint off."
        )

    _check_relay(settings)
    check_oauth(settings)
    _check_tls(settings)
    _check_operator_backup(settings)
    return settings


def _check_tls(settings: Settings) -> None:
    """Refuse a lock that is half on, misspelt, or named but unreadable (DD-46).

    Three refusals, each naming a variable and none printing a value or anything read
    from a file. Startup rather than first use, because there is no first use to refuse
    at: every half state starts a listener that answers callers the lock was meant to
    keep out, and says nothing.

    A file that opens but that OpenSSL cannot use (a key for another certificate, a file
    that is not a certificate) is left to uvicorn, which stops the process with OpenSSL's
    own reason before it listens. Parsing certificates here would be a second
    implementation of what uvicorn does a moment later.
    """
    # First, and over the process environment rather than the parsed settings: the
    # settings loader ignores a name it does not know, so ``GW_TLS_CA_FILE`` for the
    # client CA would otherwise start the workspace with no lock and no message. Names
    # are compared upper-cased because the loader reads them without regard to case.
    for name in sorted(os.environ):
        upper = name.upper()
        if upper.startswith(TLS_VARIABLE_PREFIX) and upper not in TLS_VARIABLES:
            raise ConfigError(
                f"{name}: not a setting. The three are GW_TLS_CERT_FILE, GW_TLS_KEY_FILE "
                "and GW_TLS_CLIENT_CA_FILE. An unknown name is refused rather than "
                "ignored, because ignoring it would start the workspace with no client "
                "certificate check."
            )

    paths = dict(
        zip(
            TLS_VARIABLES,
            (settings.tls_cert_file, settings.tls_key_file, settings.tls_client_ca_file),
            strict=True,
        )
    )
    present = [name for name, path in paths.items() if path is not None]
    missing = [name for name, path in paths.items() if path is None]
    if not present:
        return
    if missing:
        raise ConfigError(
            f"{', '.join(missing)}: required when {' and '.join(present)} "
            f"{'is' if len(present) == 1 else 'are'} set. Set all three to make the "
            "workspace terminate TLS and require a client certificate from that CA, or "
            "none of them to serve plain HTTP behind your own proxy. There is no TLS "
            "without the client certificate check."
        )

    # uvicorn's own failure for a file it cannot open is a traceback that names neither
    # the variable nor the path. Opened and closed, never read.
    for name, path in paths.items():
        if path is None:
            continue
        try:
            with path.open("rb"):
                pass
        except OSError as exc:
            raise ConfigError(
                f"{name}: cannot read {path} ({exc.strerror}). The process runs as uid "
                "1000 in the published image, and the file must be readable by it."
            ) from exc


def _check_operator_backup(settings: Settings) -> None:
    """Refuse a backup setting that cannot work, or that undoes its own protection (DD-39).

    Startup rather than first use, for the operator token's reason above: the caller of
    the backup route is a scheduled job, and a nightly 401 for a reason set at boot is a
    diagnosis nobody can act on from there. Each refusal names the variables and echoes
    no value.
    """
    if not settings.operator_backup:
        return
    if not settings.operator_token:
        raise ConfigError(
            "GW_OPERATOR_BACKUP: cannot be on when GW_OPERATOR_TOKEN is unset or blank. "
            "The operator backup is taken with that token, so with none every call would "
            "be refused. Set the token, or set GW_OPERATOR_BACKUP=false."
        )
    if settings.relay_token is not None and settings.relay_token == settings.operator_token:
        # The stored form of a sign-in code is keyed from the relay token (DD-45), which is
        # what keeps a backup from carrying a usable code. A deployment whose relay token
        # is also the credential the backup route accepts hands the holder of that
        # credential the key.
        raise ConfigError(
            "GW_RELAY_TOKEN and GW_OPERATOR_TOKEN: must differ when GW_OPERATOR_BACKUP is "
            "on. The relay token protects stored sign-in codes from whoever holds a "
            "backup, and the operator token takes one. Generate a separate value for each."
        )


def check_oauth(settings: Settings) -> None:
    """Refuse sign-in for apps without an address apps can reach (change 61).

    The metadata Claude and ChatGPT read names this workspace's issuer and endpoints, and
    an access token is issued for ``{GW_BASE_URL}/mcp``, so the setting is required. It
    must be ``https``: plain ``http`` is accepted only on a loopback host, which no outside
    app can reach anyway, so the test suites can run the flow on their own machine. Also
    called by ``create_app``, so a ``Settings`` built in code cannot skip it.
    """
    if not settings.oauth_enabled:
        return
    parsed = urlparse(settings.base_url or "")
    host = parsed.hostname or ""
    safe = parsed.scheme == "https" or (parsed.scheme == "http" and host in RELAY_LOOPBACK_HOSTS)
    if not settings.base_url or not safe or not host or parsed.query or parsed.fragment:
        raise ConfigError(
            "GW_BASE_URL: required, as an https address such as https://tracker.example.com, "
            "when GW_OAUTH_ENABLED is true. Claude and ChatGPT reach the workspace there. "
            "Plain http is accepted only for a loopback host (127.0.0.1, ::1 or localhost)."
        )


def _check_relay(settings: Settings) -> None:
    """Refuse a half-configured or unsafe relay at startup (change 9).

    Every refusal names the variable and none echoes a value: the token is a credential,
    and a URL may carry one in its user part, which is exactly one of the things refused.
    Startup rather than first use, for the bootstrap checks' reason: nobody at a sign-in
    page can act on a diagnosis that was set at boot.
    """
    url, token = settings.relay_url, settings.relay_token
    if url is None and token is None:
        return
    if url is None:
        raise ConfigError(
            "GW_RELAY_URL: required when GW_RELAY_TOKEN is set. Set both to turn on sign-in "
            "by emailed code, or neither to keep it off."
        )
    if token is None:
        raise ConfigError(
            "GW_RELAY_TOKEN: required when GW_RELAY_URL is set. Set both to turn on sign-in "
            "by emailed code, or neither to keep it off."
        )
    parsed = urlparse(url)
    host = parsed.hostname or ""
    safe_scheme = parsed.scheme == "https" or (
        parsed.scheme == "http" and host in RELAY_LOOPBACK_HOSTS
    )
    if (
        not safe_scheme
        or not parsed.netloc
        or not host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ConfigError(
            "GW_RELAY_URL: must be an absolute https URL with no user part, query or "
            "fragment, such as https://api.glosswork.dev/v1/relay/send. Plain http is "
            "accepted only for a loopback host (127.0.0.1, ::1 or localhost)."
        )
    if len(token) < RELAY_TOKEN_MIN_LENGTH:
        raise ConfigError(
            f"GW_RELAY_TOKEN: must be at least {RELAY_TOKEN_MIN_LENGTH} characters. The "
            "hosting control plane generates it; ask it for this workspace's token."
        )
    if settings.auth_mode == "oidc":
        raise ConfigError(
            "GW_AUTH_MODE: cannot be 'oidc' when GW_RELAY_URL is set. Sign-in by emailed "
            "code signs local accounts in, and 'oidc' mode refuses local accounts. Use "
            "'standalone' or 'both'."
        )


def main() -> None:
    """Entry point used by the container to validate config before serving traffic."""
    try:
        load_settings()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
