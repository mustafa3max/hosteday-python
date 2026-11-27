"""Single URL policy for HosteDay REST APIs, public static pages, storage media, and WebSockets."""

from __future__ import annotations

import re
from urllib.parse import SplitResult, unquote, urlsplit, urlunsplit

_WHITESPACE_RE = re.compile(r"\s")


def _origin_of(parts: SplitResult) -> str:
    """Computes the canonical HTTP(S) origin (scheme://host[:port]) without trailing slash."""
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parts.port
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        return f"{scheme}://{host}:{port}"
    return f"{scheme}://{host}"


def _http_uri(value: str) -> SplitResult:
    text = value.strip()
    if not text or _WHITESPACE_RE.search(text):
        raise ValueError("A valid HTTP(S) domain or URL is required.")

    candidate = text if "://" in text else f"https://{text}"
    parsed = urlsplit(candidate)

    scheme = parsed.scheme.lower()
    if (
        scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("A valid HTTP(S) domain or URL is required.")

    # Force port validation (raises ValueError on invalid port numbers)
    _ = parsed.port
    return parsed


def _validate_raw_path(value: str) -> None:
    path_only = value.split("?", 1)[0].split("#", 1)[0]
    for part in path_only.split("/"):
        if part in {".", ".."} or "\\" in part:
            raise ValueError("Path traversal is not supported.")
        decoded = unquote(part)
        if decoded in {".", ".."} or "\\" in decoded or "/" in decoded:
            raise ValueError("Path traversal is not supported.")


def _segments(path: str) -> list[str]:
    parts = [part for part in path.split("/") if part]
    for part in parts:
        if part in {".", ".."} or "\\" in part:
            raise ValueError("Traversal and encoded path separators are not supported.")
        decoded = unquote(part)
        if decoded in {".", ".."} or "/" in decoded or "\\" in decoded:
            raise ValueError("Traversal and encoded path separators are not supported.")
    return parts


class HostedayUrlResolver:
    """Enforces a single URL policy across REST, static pages, public media, and realtime."""

    def __init__(
        self,
        *,
        project_domain: str,
        api_base_url: str | None = None,
    ) -> None:
        self._host_origin: str = self.root(project_domain)
        self._host_parts: SplitResult = urlsplit(self._host_origin)
        self._api_parts: SplitResult = self._api_root(api_base_url or project_domain)
        self._api_origin: str = _origin_of(self._api_parts)

    @property
    def host(self) -> str:
        """Project origin, without a trailing slash or ``/api`` prefix."""
        return self._host_origin

    @property
    def api_base_url(self) -> str:
        """Effective API base URL, without a trailing slash."""
        return urlunsplit(self._api_parts)

    @staticmethod
    def root(value: str) -> str:
        """Parses a project domain while preserving explicit HTTP scheme and port."""
        parsed = _http_uri(value)
        if parsed.path not in {"", "/", "/api", "/api/"}:
            raise ValueError(
                f"Invalid project_domain '{value}': Use a domain or origin, not a resource path."
            )
        return _origin_of(parsed)

    @staticmethod
    def _api_root(value: str) -> SplitResult:
        parsed = _http_uri(value)
        segs = _segments(parsed.path)
        prefix_path = f"/{'/'.join(segs)}" if segs else "/api"
        origin = _origin_of(parsed)
        origin_parts = urlsplit(origin)
        return SplitResult(
            scheme=origin_parts.scheme,
            netloc=origin_parts.netloc,
            path=prefix_path,
            query="",
            fragment="",
        )

    @staticmethod
    def normalize_realtime_host(host: str) -> str:
        """Normalizes legacy ``ws3.hosteday.com`` to ``ws.hosteday.com``."""
        cleaned = host.strip()
        if cleaned.lower() == "ws3.hosteday.com":
            return "ws.hosteday.com"
        return cleaned

    @classmethod
    def resolve_realtime_port(cls, *, scheme: str, host: str, port: int) -> int:
        """Normalizes TLS port 8080 to 443 on ``*.hosteday.com`` hosts."""
        normalized_scheme = scheme.strip().lower()
        normalized_host = cls.normalize_realtime_host(host).lower()
        if (
            normalized_scheme == "wss"
            and normalized_host.endswith(".hosteday.com")
            and port == 8080
        ):
            return 443
        return port

    def api(self, path: str) -> str:
        """Resolves a REST API path, preventing duplicate ``/api`` and enforcing Origin Lock."""
        trimmed = path.strip()
        if "#" in trimmed:
            raise ValueError("REST URLs cannot contain fragments.")

        parsed = urlsplit(trimmed)
        if parsed.scheme or parsed.netloc:
            scheme = parsed.scheme.lower()
            if (
                scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or _origin_of(parsed) != self._api_origin
            ):
                raise ValueError("REST URLs must use the configured API origin.")
            _validate_raw_path(parsed.path)
        else:
            _validate_raw_path(trimmed)

        parts = _segments(parsed.path)
        prefix = _segments(self._api_parts.path)

        has_prefix = len(parts) >= len(prefix) and all(
            parts[i] == prefix[i] for i in range(len(prefix))
        )
        if has_prefix:
            parts = parts[len(prefix) :]
        elif parts and parts[0] == "api":
            parts = parts[1:]

        combined = [*prefix, *parts]
        final_path = f"/{'/'.join(combined)}"
        return urlunsplit(
            SplitResult(
                scheme=self._api_parts.scheme,
                netloc=self._api_parts.netloc,
                path=final_path,
                query=parsed.query,
                fragment="",
            )
        )

    def page(self, slug: str) -> str:
        """Resolves a single public static page slug under the project host."""
        trimmed = slug.strip()
        _validate_raw_path(trimmed)
        parsed = urlsplit(trimmed)
        parts = _segments(parsed.path)
        if (
            parsed.scheme
            or parsed.netloc
            or parsed.query
            or parsed.fragment
            or len(parts) != 1
        ):
            raise ValueError(f"Invalid slug '{slug}': One non-empty page slug is required.")
        return urlunsplit(
            SplitResult(
                scheme=self._host_parts.scheme,
                netloc=self._host_parts.netloc,
                path=f"/{parts[0]}",
                query="",
                fragment="",
            )
        )

    def storage(self, path: str) -> str:
        """Resolves public media under ``/storage``; preserves external HTTP(S) URLs."""
        text = path.strip()
        parsed = urlsplit(text)
        if parsed.scheme:
            scheme = parsed.scheme.lower()
            if (
                scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
            ):
                raise ValueError("Media URLs must use HTTP(S).")
            return text

        if parsed.netloc or parsed.query or parsed.fragment:
            raise ValueError("Use a relative file path or a full HTTP(S) URL.")

        _validate_raw_path(text)
        parts = _segments(parsed.path)
        if not parts:
            raise ValueError("A file path is required.")
        if parts[0] == "storage":
            parts = parts[1:]
        if not parts:
            raise ValueError("A file path is required.")

        return urlunsplit(
            SplitResult(
                scheme=self._host_parts.scheme,
                netloc=self._host_parts.netloc,
                path=f"/{'/'.join(['storage', *parts])}",
                query="",
                fragment="",
            )
        )


class HostedayStaticPages:
    """Dictionary-style accessor for HosteDay public static pages (e.g. ``static_pages['info']``)."""

    def __init__(self, resolver: HostedayUrlResolver) -> None:
        self._resolver = resolver

    def __getitem__(self, slug: str) -> str:
        return self._resolver.page(slug)

    def get(self, slug: str) -> str:
        return self._resolver.page(slug)
